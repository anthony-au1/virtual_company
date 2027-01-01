"""Fetch Exploration search results through generic web-fetch infrastructure."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from enum import StrEnum
from itertools import islice
from time import perf_counter

from pydantic import BaseModel, ConfigDict

from virtual_company.config import (
    DEFAULT_EXPLORATION_SOURCE_LIMIT,
    Settings,
    get_settings,
)
from virtual_company.llm import (
    InstrumentedLLMProvider,
    LLMConfigurationError,
    LLMProvider,
    LLMRegistry,
    LLMRole,
)
from virtual_company.observability import Observability, get_observability
from virtual_company.services.exploration_search import (
    ExplorationSearchBatchResult,
    ExplorationSearchOutcome,
    ExplorationSearchResultItem,
)
from virtual_company.services.exploration_source_ranking import (
    ExplorationSourceRankingContext,
    rank_exploration_sources,
)
from virtual_company.tools import create_web_fetch_tool
from virtual_company.tools.web_fetch import (
    WebFetchEmptyContentError,
    WebFetchHttpError,
    WebFetchInvalidUrlError,
    WebFetchNetworkError,
    WebFetchResponseTooLargeError,
    WebFetchSourceError,
    WebFetchSsrfError,
    WebFetchTimeoutError,
    WebFetchTool,
    WebFetchUnsupportedContentError,
    WebPage,
)
from virtual_company.utils.url_normalization import (
    normalize_fetch_url,
    sanitize_observability_url,
)


class ExplorationFetchOutcome(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ExplorationFetchFailureCategory(StrEnum):
    CONFIGURATION = "configuration"
    INVALID_URL = "invalid_url"
    SSRF_BLOCKED = "ssrf_blocked"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    HTTP_ERROR = "http_error"
    UNSUPPORTED_CONTENT = "unsupported_content"
    RESPONSE_TOO_LARGE = "response_too_large"
    EMPTY_CONTENT = "empty_content"
    UNEXPECTED_ERROR = "unexpected_error"


class ExplorationFetchedPage(BaseModel):
    """Transient page fields useful to later Exploration evidence extraction."""

    model_config = ConfigDict(extra="forbid")

    url: str
    final_url: str | None = None
    title: str | None = None
    content: str
    content_type: str | None = None
    truncated: bool = False


class ExplorationFetchResult(BaseModel):
    """One fetch outcome associated with its originating query and result."""

    model_config = ConfigDict(extra="forbid")

    query: str
    search_result: ExplorationSearchResultItem
    outcome: ExplorationFetchOutcome
    page: ExplorationFetchedPage | None = None
    failure_category: ExplorationFetchFailureCategory | None = None


class ExplorationFetchBatchResult(BaseModel):
    """Fetch outcomes projected onto their original search associations."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    results: list[ExplorationFetchResult]


class ExplorationFetchService:
    """Fetch search result URLs with bounded concurrency and per-URL isolation."""

    def __init__(
        self,
        web_fetch: WebFetchTool,
        *,
        concurrency: int = 5,
        source_limit: int = DEFAULT_EXPLORATION_SOURCE_LIMIT,
        ranking_provider: LLMProvider | None = None,
        ranking_timeout_seconds: float = 60,
        observability: Observability | None = None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be greater than zero")
        if source_limit < 1 or ranking_timeout_seconds <= 0:
            raise ValueError("source_limit and ranking_timeout_seconds must be positive")
        self._web_fetch = web_fetch
        self._concurrency = concurrency
        self._source_limit = source_limit
        self._ranking_provider = ranking_provider
        self._ranking_timeout_seconds = ranking_timeout_seconds
        self._observability = observability or get_observability()

    async def fetch(
        self,
        search_batch: ExplorationSearchBatchResult,
        *,
        ranking_context: ExplorationSourceRankingContext,
    ) -> ExplorationFetchBatchResult:
        """Rank and fetch unique sources up to the successful-page limit."""
        associations = [
            (query_result.query, item)
            for query_result in search_batch.query_results
            if query_result.outcome is ExplorationSearchOutcome.SUCCEEDED
            for item in query_result.results
        ]
        items_by_key: dict[str, ExplorationSearchResultItem] = {}
        for _, item in associations:
            items_by_key.setdefault(self._url_key(item.url), item)
        ordered = await rank_exploration_sources(
            list(items_by_key.values()),
            ranking_context,
            source_limit=self._source_limit,
            provider=self._ranking_provider,
            timeout_seconds=self._ranking_timeout_seconds,
            observability=self._observability,
        )
        provider = str(getattr(self._web_fetch, "provider", "unknown"))
        metadata = {
            "provider": provider,
            "result_count": len(associations),
            "unique_url_count": len(ordered),
            "source_limit": self._source_limit,
            "concurrency_limit": self._concurrency,
        }
        self._observability.event("exploration_fetch_batch_started", **metadata)
        batch_started = perf_counter()
        outcomes: dict[
            str, tuple[ExplorationFetchedPage | None, ExplorationFetchFailureCategory | None]
        ] = {}
        admitted_count = 0
        remaining_candidates = iter(ordered)
        try:
            with self._observability.span("exploration.fetch_batch", **metadata):
                while admitted_count < self._source_limit:
                    available_slots = self._source_limit - admitted_count
                    wave = list(
                        islice(remaining_candidates, min(self._concurrency, available_slots))
                    )
                    if not wave:
                        break
                    fetch_tasks = [
                        asyncio.create_task(self._fetch_one(item.url, provider))
                        for item in wave
                    ]
                    try:
                        fetched = await asyncio.gather(*fetch_tasks)
                    except BaseException:
                        for task in fetch_tasks:
                            if not task.done():
                                task.cancel()
                        await asyncio.gather(*fetch_tasks, return_exceptions=True)
                        raise
                    for item, outcome in zip(wave, fetched, strict=True):
                        outcomes[self._url_key(item.url)] = outcome
                    admitted_count += sum(page is not None for page, _ in fetched)
        except Exception as error:
            self._observability.event(
                "exploration_fetch_batch_failed",
                duration_ms=int((perf_counter() - batch_started) * 1000),
                error_type=type(error).__name__,
                **metadata,
            )
            raise

        results: list[ExplorationFetchResult] = []
        for query, search_result in associations:
            outcome = outcomes.get(self._url_key(search_result.url))
            if outcome is None:
                continue
            page, failure = outcome
            results.append(
                ExplorationFetchResult(
                    query=query,
                    search_result=search_result,
                    outcome=(
                        ExplorationFetchOutcome.SUCCEEDED
                        if page is not None
                        else ExplorationFetchOutcome.FAILED
                    ),
                    page=page,
                    failure_category=failure,
                )
            )

        success_count = sum(result.outcome is ExplorationFetchOutcome.SUCCEEDED for result in results)
        self._observability.event(
            "exploration_fetch_batch_completed",
            duration_ms=int((perf_counter() - batch_started) * 1000),
            succeeded_result_count=success_count,
            failed_result_count=len(results) - success_count,
            attempted_source_count=len(outcomes),
            backfill_attempt_count=max(0, len(outcomes) - self._source_limit),
            admitted_source_count=admitted_count,
            **metadata,
        )
        return ExplorationFetchBatchResult(provider=provider, results=results)

    async def _fetch_one(
        self, url: str, provider: str
    ) -> tuple[ExplorationFetchedPage | None, ExplorationFetchFailureCategory | None]:
        safe_url = sanitize_observability_url(url)
        metadata = {"provider": provider, "url": safe_url}
        started = perf_counter()
        self._observability.event("exploration_fetch_started", **metadata)
        try:
            page = await self._web_fetch.fetch(url)
        except WebFetchSourceError as error:
            category = self._failure_category(error)
            self._observability.event(
                "exploration_fetch_failed",
                duration_ms=int((perf_counter() - started) * 1000),
                failure_category=category.value,
                **metadata,
            )
            return None, category

        mapped_page = self._map_page(page)
        self._observability.event(
            "exploration_fetch_completed",
            duration_ms=int((perf_counter() - started) * 1000),
            content_type=page.content_type,
            content_chars=len(page.content),
            truncated=page.truncated,
            final_url=sanitize_observability_url(page.final_url)
            if page.final_url
            else None,
            **metadata,
        )
        return mapped_page, None

    @staticmethod
    def _map_page(page: WebPage) -> ExplorationFetchedPage:
        return ExplorationFetchedPage(
            url=page.url,
            final_url=page.final_url,
            title=page.title,
            content=page.content,
            content_type=page.content_type,
            truncated=page.truncated,
        )

    @staticmethod
    def _failure_category(error: WebFetchSourceError) -> ExplorationFetchFailureCategory:
        categories: Sequence[
            tuple[type[Exception], ExplorationFetchFailureCategory]
        ] = (
            (WebFetchTimeoutError, ExplorationFetchFailureCategory.TIMEOUT),
            (WebFetchNetworkError, ExplorationFetchFailureCategory.NETWORK_ERROR),
            (WebFetchHttpError, ExplorationFetchFailureCategory.HTTP_ERROR),
            (WebFetchInvalidUrlError, ExplorationFetchFailureCategory.INVALID_URL),
            (WebFetchSsrfError, ExplorationFetchFailureCategory.SSRF_BLOCKED),
            (
                WebFetchUnsupportedContentError,
                ExplorationFetchFailureCategory.UNSUPPORTED_CONTENT,
            ),
            (
                WebFetchResponseTooLargeError,
                ExplorationFetchFailureCategory.RESPONSE_TOO_LARGE,
            ),
            (WebFetchEmptyContentError, ExplorationFetchFailureCategory.EMPTY_CONTENT),
        )
        for error_type, category in categories:
            if isinstance(error, error_type):
                return category
        return ExplorationFetchFailureCategory.UNEXPECTED_ERROR

    @staticmethod
    def _url_key(url: str) -> str:
        try:
            return normalize_fetch_url(url)
        except ValueError:
            return url.strip()


def create_configured_exploration_fetch_service(
    settings: Settings | None = None,
    *,
    observability: Observability | None = None,
) -> ExplorationFetchService:
    """Build Exploration fetch using generic configured WebFetch infrastructure."""
    resolved_settings = settings or get_settings()
    provider: LLMProvider | None
    try:
        provider = InstrumentedLLMProvider(
            LLMRegistry(resolved_settings).for_role(LLMRole.EXPLORATION_SOURCE_RANKING),
            observability=observability,
            capture_io=False,
        )
    except LLMConfigurationError:
        provider = None
    return ExplorationFetchService(
        create_web_fetch_tool(resolved_settings),
        concurrency=resolved_settings.web_fetch_concurrency,
        source_limit=resolved_settings.exploration_max_selected_sources_per_obligation,
        ranking_provider=provider,
        ranking_timeout_seconds=resolved_settings.exploration_source_ranking_timeout_seconds,
        observability=observability,
    )
