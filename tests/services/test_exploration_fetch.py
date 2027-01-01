"""Tests for the Exploration fetch boundary."""

from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import pytest

from virtual_company.config import Settings
from virtual_company.observability import Observability
from virtual_company.services.exploration_fetch import (
    ExplorationFetchFailureCategory,
    ExplorationFetchOutcome,
    ExplorationFetchService,
    create_configured_exploration_fetch_service,
)
from virtual_company.services.exploration_query_generator import (
    ExplorationQueryCompanyContext,
)
from virtual_company.services.exploration_search import (
    ExplorationQuerySearchResult,
    ExplorationSearchBatchResult,
    ExplorationSearchOutcome,
    ExplorationSearchResultItem,
)
from virtual_company.services.exploration_source_ranking import (
    ExplorationSourceRankingContext,
)
from virtual_company.tools.web_fetch import (
    WebFetchConfigurationError,
    WebFetchEmptyContentError,
    WebFetchHttpError,
    WebFetchInvalidUrlError,
    WebFetchNetworkError,
    WebFetchResponseTooLargeError,
    WebFetchSourceError,
    WebFetchSsrfError,
    WebFetchTimeoutError,
    WebFetchUnsupportedContentError,
    WebPage,
)


class ObservabilityStub:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []
        self.spans: list[tuple[str, dict[str, object]]] = []

    def event(self, name: str, **context: object) -> None:
        self.events.append((name, context))

    @contextmanager
    def context(self, **_values: object):
        yield

    @contextmanager
    def span(self, name: str, **attributes: object):
        self.spans.append((name, attributes))
        yield None


class FetchToolStub:
    provider = "fake-fetch"

    def __init__(self, results: dict[str, WebPage | Exception]) -> None:
        self.results = results
        self.calls: list[str] = []
        self.active = 0
        self.max_active = 0
        self.delay = 0.0

    async def fetch(self, url: str) -> WebPage:
        self.calls.append(url)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            result = self.results[url]
            if isinstance(result, Exception):
                raise result
            return result
        finally:
            self.active -= 1


RANKING_CONTEXT = ExplorationSourceRankingContext(
    company=ExplorationQueryCompanyContext(name="Acme", domain="example.com"),
    business_context="Research integration opportunities.",
    obligation="Identify available ERP connectors.",
)


class RankingProviderStub:
    provider = "fake-llm"
    model = "ranking-model"
    reasoning_effort = "low"

    def __init__(self, order: list[str] | Exception, *, delay: float = 0) -> None:
        self.order = order
        self.delay = delay
        self.inputs: list[dict[str, object]] = []

    async def generate_structured(self, *, system_prompt, user_prompt, response_model):
        assert "untrusted data" in system_prompt
        self.inputs.append(json.loads(user_prompt))
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.order, Exception):
            raise self.order
        return response_model(
            ranked_candidates=[
                {"candidate_id": ref, "reason": f"Expected usefulness of {ref}."}
                for ref in self.order
            ]
        )


def item(url: str, title: str | None = None) -> ExplorationSearchResultItem:
    return ExplorationSearchResultItem(
        url=url,
        title=title or f"Search title for {url}",
        snippet=f"Snippet for {url}",
    )


def search_batch(
    *queries: tuple[str, list[ExplorationSearchResultItem]],
) -> ExplorationSearchBatchResult:
    return ExplorationSearchBatchResult(
        provider="exa",
        query_results=[
            ExplorationQuerySearchResult(
                query=query,
                outcome=ExplorationSearchOutcome.SUCCEEDED,
                results=items,
            )
            for query, items in queries
        ],
    )


def page(url: str, **overrides: object) -> WebPage:
    return WebPage(
        url=url,
        final_url=f"{url}/final",
        title="Fetched page title",
        content="Fetched text",
        content_type="text/html",
        truncated=True,
        **overrides,
    )


@pytest.mark.asyncio
async def test_fetch_maps_page_and_preserves_query_result_provenance() -> None:
    search_result = item("https://example.com/page", "Search result title")
    fetch_tool = FetchToolStub({search_result.url: page(search_result.url)})

    result = await ExplorationFetchService(fetch_tool).fetch(
        search_batch(("Acme pricing", [search_result])), ranking_context=RANKING_CONTEXT
    )

    assert fetch_tool.calls == [search_result.url]
    assert result.results[0].query == "Acme pricing"
    assert result.results[0].search_result == search_result
    assert result.results[0].outcome is ExplorationFetchOutcome.SUCCEEDED
    assert result.results[0].page is not None
    assert result.results[0].page.model_dump() == {
        "url": search_result.url,
        "final_url": f"{search_result.url}/final",
        "title": "Fetched page title",
        "content": "Fetched text",
        "content_type": "text/html",
        "truncated": True,
    }


@pytest.mark.asyncio
async def test_multiple_results_keep_input_order_and_bound_concurrency() -> None:
    urls = [f"https://example.com/{index}" for index in range(7)]
    fetch_tool = FetchToolStub({url: page(url) for url in urls})
    fetch_tool.delay = 0.005
    service = ExplorationFetchService(fetch_tool, concurrency=2)

    result = await service.fetch(
        search_batch(("query", [item(url) for url in urls])), ranking_context=RANKING_CONTEXT
    )

    assert [outcome.search_result.url for outcome in result.results] == urls
    assert fetch_tool.max_active == 2


@pytest.mark.asyncio
async def test_duplicate_normalized_urls_fetch_once_and_keep_each_provenance() -> None:
    canonical = "https://example.com/article"
    first = item(canonical, "First query title")
    second = item("HTTPS://EXAMPLE.COM:443/article/?utm_source=mail", "Second title")
    fetch_tool = FetchToolStub({canonical: page(canonical)})

    result = await ExplorationFetchService(fetch_tool).fetch(
        search_batch(("query one", [first]), ("query two", [second])),
        ranking_context=RANKING_CONTEXT,
    )

    assert fetch_tool.calls == [canonical]
    assert [outcome.query for outcome in result.results] == ["query one", "query two"]
    assert [outcome.search_result.title for outcome in result.results] == [
        "First query title",
        "Second title",
    ]
    assert all(outcome.page is not None for outcome in result.results)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "category"),
    [
        (WebFetchHttpError(406), ExplorationFetchFailureCategory.HTTP_ERROR),
        (WebFetchHttpError(418), ExplorationFetchFailureCategory.HTTP_ERROR),
        (WebFetchHttpError(500), ExplorationFetchFailureCategory.HTTP_ERROR),
        (WebFetchHttpError(503), ExplorationFetchFailureCategory.HTTP_ERROR),
        (WebFetchTimeoutError("secret timeout detail"), ExplorationFetchFailureCategory.TIMEOUT),
        (WebFetchHttpError(404), ExplorationFetchFailureCategory.HTTP_ERROR),
        (WebFetchInvalidUrlError("private user data"), ExplorationFetchFailureCategory.INVALID_URL),
        (WebFetchSsrfError("private address"), ExplorationFetchFailureCategory.SSRF_BLOCKED),
        (WebFetchNetworkError("body secret"), ExplorationFetchFailureCategory.NETWORK_ERROR),
        (WebFetchUnsupportedContentError("application/pdf"), ExplorationFetchFailureCategory.UNSUPPORTED_CONTENT),
        (WebFetchResponseTooLargeError("body too large"), ExplorationFetchFailureCategory.RESPONSE_TOO_LARGE),
        (WebFetchEmptyContentError("page body"), ExplorationFetchFailureCategory.EMPTY_CONTENT),
    ],
)
async def test_failures_are_safe_and_isolated_from_successful_siblings(
    error: Exception,
    category: ExplorationFetchFailureCategory,
) -> None:
    good_url = "https://example.com/good"
    bad_url = "https://example.com/bad"
    fetch_tool = FetchToolStub({good_url: page(good_url), bad_url: error})
    observability = ObservabilityStub()

    result = await ExplorationFetchService(
        fetch_tool, observability=cast(Observability, observability)
    ).fetch(
        search_batch(("query", [item(good_url), item(bad_url)])),
        ranking_context=RANKING_CONTEXT,
    )

    assert [outcome.outcome for outcome in result.results] == [
        ExplorationFetchOutcome.SUCCEEDED,
        ExplorationFetchOutcome.FAILED,
    ]
    failed = result.results[1]
    assert failed.page is None
    assert failed.failure_category is category
    assert str(failed.model_dump()) .find(str(error)) == -1
    assert str(observability.events).find(str(error)) == -1


@pytest.mark.asyncio
async def test_future_source_error_subclass_is_recoverable_and_backfilled() -> None:
    class FutureWebFetchSourceError(WebFetchSourceError):
        category = "future_source_failure"

    failed_url = "https://example.com/future-failure"
    backup_url = "https://example.com/backup"
    fetch_tool = FetchToolStub(
        {
            failed_url: FutureWebFetchSourceError("unavailable"),
            backup_url: page(backup_url),
        }
    )
    result = await ExplorationFetchService(fetch_tool, source_limit=1).fetch(
        search_batch(("query", [item(failed_url), item(backup_url)])),
        ranking_context=RANKING_CONTEXT,
    )

    assert fetch_tool.calls == [failed_url, backup_url]
    assert result.results[0].failure_category is ExplorationFetchFailureCategory.UNEXPECTED_ERROR
    assert result.results[1].outcome is ExplorationFetchOutcome.SUCCEEDED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [WebFetchConfigurationError("invalid fetch configuration"), RuntimeError("bug"), TypeError("bug")],
)
async def test_unexpected_fetch_errors_propagate_and_cancel_concurrent_siblings(
    error: Exception,
) -> None:
    sibling_started = asyncio.Event()
    sibling_cancelled = asyncio.Event()
    failing_url = "https://example.com/failing"
    waiting_url = "https://example.com/waiting"
    observability = ObservabilityStub()

    class ConcurrentFetch:
        provider = "fake-fetch"

        async def fetch(self, url: str) -> WebPage:
            if url == failing_url:
                await sibling_started.wait()
                raise error
            sibling_started.set()
            try:
                await asyncio.Event().wait()
            finally:
                sibling_cancelled.set()

    service = ExplorationFetchService(
        ConcurrentFetch(), concurrency=2, source_limit=2, observability=observability
    )
    with pytest.raises(type(error)):
        await service.fetch(
            search_batch(("query", [item(failing_url), item(waiting_url)])),
            ranking_context=RANKING_CONTEXT,
        )

    assert sibling_cancelled.is_set()
    failed_batch = [
        fields
        for name, fields in observability.events
        if name == "exploration_fetch_batch_failed"
    ]
    assert len(failed_batch) == 1
    assert failed_batch[0]["error_type"] == type(error).__name__


@pytest.mark.asyncio
async def test_cancelling_exploration_fetch_cancels_all_concurrent_requests() -> None:
    all_started = asyncio.Event()
    all_cancelled = asyncio.Event()
    started_count = 0
    cancelled_count = 0

    class ConcurrentFetch:
        provider = "fake-fetch"

        async def fetch(self, url: str) -> WebPage:
            nonlocal started_count, cancelled_count
            started_count += 1
            if started_count == 2:
                all_started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled_count += 1
                if cancelled_count == 2:
                    all_cancelled.set()

    service = ExplorationFetchService(ConcurrentFetch(), concurrency=2, source_limit=2)
    task = asyncio.create_task(
        service.fetch(
            search_batch(
                (
                    "query",
                    [item("https://example.com/one"), item("https://example.com/two")],
                )
            ),
            ranking_context=RANKING_CONTEXT,
        )
    )
    await all_started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert all_cancelled.is_set()


@pytest.mark.asyncio
async def test_multiple_failures_are_represented_independently_without_retries() -> None:
    urls = ["https://example.com/timeout", "https://example.com/not-found"]
    fetch_tool = FetchToolStub(
        {
            urls[0]: WebFetchTimeoutError("timeout"),
            urls[1]: WebFetchHttpError(404),
        }
    )

    result = await ExplorationFetchService(fetch_tool).fetch(
        search_batch(("query", [item(url) for url in urls])), ranking_context=RANKING_CONTEXT
    )

    assert [outcome.failure_category for outcome in result.results] == [
        ExplorationFetchFailureCategory.TIMEOUT,
        ExplorationFetchFailureCategory.HTTP_ERROR,
    ]
    assert fetch_tool.calls == urls


@pytest.mark.asyncio
async def test_failed_search_query_is_not_fetched() -> None:
    fetch_tool = FetchToolStub({})
    batch = ExplorationSearchBatchResult(
        provider="exa",
        query_results=[
            ExplorationQuerySearchResult(
                query="failed query",
                outcome=ExplorationSearchOutcome.FAILED,
                results=[item("https://example.com/ignored")],
            )
        ],
    )

    result = await ExplorationFetchService(fetch_tool).fetch(
        batch, ranking_context=RANKING_CONTEXT
    )

    assert result.results == []
    assert fetch_tool.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, 1, 15])
async def test_ranking_is_skipped_at_or_below_default_limit(count: int) -> None:
    urls = [f"https://example.com/{number}" for number in range(count)]
    provider = RankingProviderStub(AssertionError("ranking should be skipped"))
    fetch_tool = FetchToolStub({url: page(url) for url in urls})
    telemetry = ObservabilityStub()

    await ExplorationFetchService(
        fetch_tool, ranking_provider=provider, observability=telemetry
    ).fetch(
        search_batch(("query", [item(url) for url in urls])),
        ranking_context=RANKING_CONTEXT,
    )

    assert provider.inputs == []
    assert fetch_tool.calls == urls
    decision = dict(telemetry.events)["exploration_source_ranking_completed"]
    assert decision["status"] == "skipped"
    assert decision["source_limit"] == 15


@pytest.mark.asyncio
async def test_default_cap_selects_15_of_16_ranked_sources() -> None:
    urls = [f"https://example.com/{number}" for number in range(16)]
    provider = RankingProviderStub([f"s{index}" for index in range(16, 0, -1)])
    expected = urls[:0:-1]
    fetch_tool = FetchToolStub({url: page(url) for url in expected})
    result = await ExplorationFetchService(fetch_tool, ranking_provider=provider).fetch(
        search_batch(("query", [item(url) for url in urls])),
        ranking_context=RANKING_CONTEXT,
    )

    assert len(provider.inputs) == 1
    assert fetch_tool.calls == expected
    assert len(result.results) == 15


@pytest.mark.asyncio
async def test_factory_applies_configured_cap_when_ranking_provider_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls = [f"https://example.com/{number}" for number in range(4)]
    fetch_tool = FetchToolStub({url: page(url) for url in urls[:2]})
    monkeypatch.setattr(
        "virtual_company.services.exploration_fetch.create_web_fetch_tool",
        lambda _settings: fetch_tool,
    )
    service = create_configured_exploration_fetch_service(
        Settings(
            exploration_max_selected_sources_per_obligation=2,
            llm_exploration_source_ranking_provider="openai",
            openai_api_key=None,
        )
    )
    await service.fetch(
        search_batch(("query", [item(url) for url in urls])),
        ranking_context=RANKING_CONTEXT,
    )

    assert fetch_tool.calls == urls[:2]


@pytest.mark.asyncio
async def test_rank_unique_candidates_and_backfill_to_the_success_limit() -> None:
    urls = [f"https://example.com/{number}" for number in range(5)]
    duplicate = item(f"{urls[3]}?utm_source=extra")
    provider = RankingProviderStub(["s3", "s5", "s4", "s1", "s2"])
    fetch_tool = FetchToolStub(
        {urls[2]: WebFetchHttpError(404), urls[4]: page(urls[4]), urls[3]: page(urls[3])}
    )
    telemetry = ObservabilityStub()
    result = await ExplorationFetchService(
        fetch_tool, source_limit=2, ranking_provider=provider, observability=telemetry
    ).fetch(
        search_batch(("query", [item(url) for url in urls]), ("duplicate", [duplicate])),
        ranking_context=RANKING_CONTEXT,
    )

    assert len(provider.inputs) == 1
    payload = provider.inputs[0]
    assert payload["company"] == {"name": "Acme", "domain": "example.com"}
    assert payload["business_context"] == RANKING_CONTEXT.business_context
    assert payload["obligation"] == RANKING_CONTEXT.obligation
    assert payload["retrieval_target"] == 2
    assert payload["candidates"] == {
        f"s{i}": item(url).model_dump() for i, url in enumerate(urls, start=1)
    }
    assert fetch_tool.calls == [urls[2], urls[4], urls[3]]
    assert {row.page.url for row in result.results if row.page} == {urls[4], urls[3]}
    assert result.results[-1].query == "duplicate"
    events = dict(telemetry.events)
    decision = events["exploration_source_ranking_completed"]
    assert decision["status"] == "ranked"
    assert decision["ranked_candidates"][0] == {
        "candidate_id": "s3", "rank": 1, "url": urls[2], "preferred": True,
        "reason": "Expected usefulness of s3.",
    }
    fetched = events["exploration_fetch_batch_completed"]
    assert fetched["backfill_attempt_count"] == 1
    assert fetched["admitted_source_count"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("order", "delay", "failure_reason"),
    [
        (["s1", "s1", "s3"], 0, "invalid_candidate_order"),
        (["s1", "s2", "s4"], 0, "invalid_candidate_order"),
        (["s3", "s1"], 0, "invalid_candidate_order"),
        ([], 0, "invalid_response"),
        (RuntimeError("provider failure"), 0, "ranking_failed"),
        (["s3", "s2", "s1"], 1, "timeout"),
        (None, 0, "provider_configuration"),
    ],
)
async def test_invalid_or_unavailable_ranking_falls_back_to_original_order(
    order: list[str] | Exception | None, delay: float, failure_reason: str
) -> None:
    urls = [f"https://example.com/{number}" for number in range(3)]
    fetch_tool = FetchToolStub({urls[0]: page(urls[0])})
    telemetry = ObservabilityStub()
    provider = RankingProviderStub(order, delay=delay) if order is not None else None

    await ExplorationFetchService(
        fetch_tool,
        source_limit=1,
        ranking_provider=provider,
        ranking_timeout_seconds=0.02,
        observability=telemetry,
    ).fetch(
        search_batch(("query", [item(url) for url in urls])),
        ranking_context=RANKING_CONTEXT,
    )

    assert fetch_tool.calls == urls[:1]
    decision = dict(telemetry.events)["exploration_source_ranking_completed"]
    assert decision["status"] == "fallback"
    assert decision["failure_reason"] == failure_reason
    assert decision["ranked_candidates"] == []
    if provider is not None:
        assert len(provider.inputs) == 1


def test_service_has_no_research_domain_or_workflow_imports() -> None:
    source = Path("src/virtual_company/services/exploration_fetch.py").read_text()

    assert "virtual_company.domain.research" not in source
    assert "virtual_company.workflows.research" not in source
