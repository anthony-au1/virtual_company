"""Discover and persist public contacts for an approved Engagement Strategy."""

import asyncio
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from time import perf_counter
from unicodedata import normalize
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.config import Settings, get_settings
from virtual_company.db.models import (
    EngagementContact,
    EngagementContactDiscoveryRun,
    EngagementStrategy,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryRunStatus,
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementStrategyStatus,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import ContactCreate, TargetRoleInput
from virtual_company.llm import (
    InstrumentedLLMProvider,
    LLMProvider,
    LLMRegistry,
    LLMRole,
    LLMStructuredOutputError,
)
from virtual_company.observability import get_observability
from virtual_company.repositories.engagement_contact import EngagementContactRepository
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)
from virtual_company.repositories.workflow_execution import WorkflowExecutionRepository
from virtual_company.services.engagement_contact_discovery_diagnostics import (
    SearchDiagnostic,
    SourceDiagnostic,
    observe_source,
    trace_text,
)
from virtual_company.services.engagement_contact_discovery_stats import (
    ContactDiscoveryStats,
)
from virtual_company.services.engagement_contact_matching import (
    GroundedContactCandidate,
    GroundingDiagnostic,
    compact,
    deduplicate_contacts,
    ground_contact,
    public_source_url,
    source_url_key,
)
from virtual_company.services.engagement_contact_ranking import select_ranked_contacts
from virtual_company.services.engagement_contact_roles import (
    require_usable_target_roles,
)
from virtual_company.services.engagement_contact_source_ranking import (
    rank_contact_sources,
)
from virtual_company.services.engagement_content_suitability import (
    technical_placeholder_reason,
)
from virtual_company.tools.registry import create_web_fetch_tool, create_web_search_tool
from virtual_company.tools.web_fetch import (
    WebFetchEmptyContentError,
    WebFetchHttpError,
    WebFetchNetworkError,
    WebFetchSourceError,
    WebFetchTimeoutError,
    WebFetchTool,
    WebFetchUnsupportedContentError,
)
from virtual_company.tools.web_search import (
    SearchResult,
    WebSearchTimeoutError,
    WebSearchTool,
)
from virtual_company.utils.url_normalization import normalize_domain
from virtual_company.workflows.engagement.prompts import (
    CONTACT_EXTRACTION_PROMPT,
    CONTACT_QUERY_GENERATION_PROMPT,
    contact_extraction_system_prompt,
    contact_extraction_user_prompt,
    contact_query_generation_system_prompt,
    contact_query_generation_user_prompt,
)
from virtual_company.workflows.engagement.schemas import (
    MAX_CANDIDATES_PER_PAGE,
    ContactFinding,
    ContactFindings,
    ContactQueryPlan,
    ContactSearchQuery,
)

_QUERY_GENERATION_TIMEOUT_SECONDS = 30
_SEARCH_TIMEOUT_SECONDS = 30
_EXTRACTION_TIMEOUT_SECONDS = 60
_MAX_PAGE_CHARS = 30_000
@dataclass(frozen=True)
class _Context:
    company_name: str
    domain: str | None
    roles_by_ref: dict[str, TargetRoleInput]
    prompt_context: dict[str, object]
    query_context: dict[str, object]
    ranking_context: dict[str, object]


class EngagementContactDiscoveryService:
    """Engine for one existing Discovery Run, independent of its worker lifecycle."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        search: WebSearchTool,
        fetch: WebFetchTool,
        extraction: LLMProvider,
        query_generation: LLMProvider,
        source_ranking: LLMProvider,
        ranking: LLMProvider,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._contacts = EngagementContactRepository(session)
        self._strategies = EngagementStrategyRepository(session)
        self._search = search
        self._fetch = fetch
        self._extraction = extraction
        self._query_generation = query_generation
        self._source_ranking = source_ranking
        self._ranking = ranking
        self._settings = settings or get_settings()

    async def discover_contacts_for_strategy(
        self,
        strategy_id: UUID,
        discovery_run_id: UUID,
        *,
        execution_id: UUID | None = None,
    ) -> list[EngagementContact]:
        observability = get_observability()
        stats = ContactDiscoveryStats(
            configured_max_query_count=self._settings.contact_discovery_max_queries,
            effective_results_per_query=min(
                self._settings.contact_discovery_results_per_query,
                self._settings.web_search_max_results,
            ),
            effective_candidates_per_page=min(
                self._settings.contact_discovery_max_candidates,
                MAX_CANDIDATES_PER_PAGE,
            ),
            effective_max_contact_count=self._settings.contact_discovery_max_contacts,
            configured_source_limit=self._settings.contact_discovery_max_candidates,
            effective_source_limit=min(
                self._settings.contact_discovery_max_candidates,
                self._settings.web_search_max_total_results,
            ),
        )
        started = perf_counter()
        outcome = "failed"
        error_category: str | None = None
        with observability.context(
            engagement_strategy_id=str(strategy_id),
            engagement_contact_discovery_run_id=str(discovery_run_id),
            workflow_execution_id=str(execution_id) if execution_id else None,
        ):
            observability.event("engagement_contact_discovery_started")
            try:
                stats.start("context")
                context = await self._load_context(strategy_id, discovery_run_id)
                stats.target_role_count = len(context.roles_by_ref)
                stats.complete("context")
                grounded = await self._discover(context, stats)
                stats.start("deduplication")
                dedup_started = perf_counter()
                try:
                    eligible = deduplicate_contacts(grounded)
                finally:
                    stats.deduplication_duration_ms = int(
                        (perf_counter() - dedup_started) * 1000
                    )
                stats.deduplicated_candidate_count = len(eligible)
                stats.duplicate_candidates_removed = len(grounded) - len(eligible)
                stats.complete("deduplication")
                stats.start("ranking")
                ranking_started = perf_counter()
                try:
                    batch = await select_ranked_contacts(
                        eligible,
                        context.ranking_context,
                        provider=self._ranking,
                        max_contacts=self._settings.contact_discovery_max_contacts,
                        summary_callback=stats.record_ranking,
                    )
                finally:
                    stats.ranking_duration_ms = int(
                        (perf_counter() - ranking_started) * 1000
                    )
                stats.complete("ranking")
                batch = [
                    contact.model_copy(update={"rank": rank})
                    for rank, contact in enumerate(batch, start=1)
                ]
                stats.start("persistence")
                stats.persistence_selected_count = len(batch)
                persist_started = perf_counter()
                try:
                    contacts = await self._persist(
                        strategy_id, discovery_run_id, batch, execution_id
                    )
                finally:
                    stats.persistence_duration_ms = int(
                        (perf_counter() - persist_started) * 1000
                    )
                stats.persisted_contact_count = len(contacts)
                stats.persistence_outcome = "committed"
                stats.complete("persistence")
            except Exception as error:
                error_category = type(error).__name__
                if stats.stage == "ranking":
                    stats.record_ranking_failure(
                        executed=len(eligible) > 1,
                        provider=str(getattr(self._ranking, "provider", "unknown")),
                        model=str(getattr(self._ranking, "model", "unknown")),
                    )
                stats.failure_stage = stats.stage
                stats.stage_outcomes[stats.stage] = "failed"
                if stats.stage == "persistence":
                    stats.persistence_outcome = "failed"
                observability.event(
                    "engagement_contact_discovery_failed",
                    error_type=type(error).__name__,
                )
                raise
            except asyncio.CancelledError as error:
                outcome = "cancelled"
                error_category = type(error).__name__
                if stats.stage == "ranking":
                    stats.record_ranking_failure(
                        executed=len(eligible) > 1,
                        provider=str(getattr(self._ranking, "provider", "unknown")),
                        model=str(getattr(self._ranking, "model", "unknown")),
                    )
                stats.failure_stage = stats.stage
                stats.stage_outcomes[stats.stage] = "cancelled"
                if stats.stage == "persistence":
                    stats.persistence_outcome = "cancelled"
                raise
            else:
                outcome = "completed"
                observability.event(
                    "engagement_contact_discovery_finished",
                    contact_count=len(contacts),
                )
                return contacts
            finally:
                observability.event(
                    "engagement_contact_discovery_summary",
                    engagement_strategy_id=str(strategy_id),
                    engagement_contact_discovery_run_id=str(discovery_run_id),
                    workflow_execution_id=str(execution_id) if execution_id else None,
                    terminal_outcome=outcome,
                    error_category=error_category,
                    **stats.payload(int((perf_counter() - started) * 1000)),
                )

    async def _load_context(self, strategy_id: UUID, run_id: UUID) -> _Context:
        async with self._session.begin():
            await self._require_discovery_run(
                await self._contacts.get_discovery_run(run_id), strategy_id, run_id
            )
            strategy = await self._strategies.get_discovery_context(strategy_id)
            if strategy is None:
                raise EngagementNotFoundError("Engagement Strategy not found")
            if strategy.status != EngagementStrategyStatus.APPROVED:
                raise EngagementConflictError(
                    "Contact Discovery requires an approved Strategy"
                )
            return _project_context(strategy)

    async def _require_discovery_run(
        self, run: EngagementContactDiscoveryRun | None, strategy_id: UUID, run_id: UUID
    ) -> None:
        if run is None:
            raise EngagementNotFoundError("Contact Discovery Run not found")
        if run.engagement_strategy_id != strategy_id:
            raise EngagementOwnershipError(
                "Contact Discovery Run belongs to another Strategy"
            )
        if run.status not in {
            ContactDiscoveryRunStatus.QUEUED,
            ContactDiscoveryRunStatus.RUNNING,
        }:
            raise EngagementConflictError("Contact Discovery Run is terminal")
        if await self._contacts.has_contacts(run_id):
            raise EngagementConflictError("Contact Discovery Run already has contacts")

    async def _persist(
        self,
        strategy_id: UUID,
        run_id: UUID,
        batch: list[ContactCreate],
        execution_id: UUID | None = None,
    ) -> list[EngagementContact]:
        async with self._session.begin():
            if execution_id is not None:
                await WorkflowExecutionRepository(self._session).lock_running_ownership(
                    workflow_type="engagement_contact_discovery",
                    run_id=run_id,
                    execution_id=execution_id,
                )
            elif await self._contacts.has_execution(run_id):
                raise EngagementConflictError(
                    "Contact Discovery execution ownership is required"
                )
            await self._require_discovery_run(
                await self._contacts.get_discovery_run_for_update(run_id),
                strategy_id,
                run_id,
            )
            return await self._contacts.create_contacts(run_id, batch) if batch else []

    async def _generate_queries(
        self, context: _Context, stats: ContactDiscoveryStats
    ) -> list[ContactSearchQuery]:
        max_queries = self._settings.contact_discovery_max_queries
        stats.start("query_generation")
        stats.configured_max_query_count = max_queries
        observability = get_observability()
        metadata = {
            "provider": getattr(self._query_generation, "provider", None),
            "model": getattr(self._query_generation, "model", None),
            "max_queries": max_queries,
        }
        started = perf_counter()
        query_count = None
        try:
            with observability.context(
                prompt_name=CONTACT_QUERY_GENERATION_PROMPT.name,
                prompt_version=CONTACT_QUERY_GENERATION_PROMPT.version,
                reasoning_effort=getattr(
                    self._query_generation, "reasoning_effort", None
                ),
            ):
                try:
                    async with asyncio.timeout(_QUERY_GENERATION_TIMEOUT_SECONDS):
                        response = await self._query_generation.generate_structured(
                            system_prompt=contact_query_generation_system_prompt(),
                            user_prompt=contact_query_generation_user_prompt(
                                context.query_context, max_queries=max_queries
                            ),
                            response_model=ContactQueryPlan,
                        )
                    raw = (
                        response.model_dump()
                        if isinstance(response, BaseModel)
                        else response
                    )
                    plan = ContactQueryPlan.model_validate(raw)
                    query_count = len(plan.queries)
                    queries = _validate_query_plan(
                        plan, set(context.roles_by_ref), max_queries
                    )
                except (
                    ValidationError,
                    LLMStructuredOutputError,
                    EngagementValidationError,
                ) as error:
                    stats.generated_query_count = query_count
                    stats.query_validation_outcome = "invalid"
                    observability.event(
                        "engagement_contact_query_generation_failed",
                        validation_outcome="invalid",
                        generated_query_count=query_count,
                        error_type=type(error).__name__,
                        duration_ms=int((perf_counter() - started) * 1000),
                        **metadata,
                    )
                    raise EngagementValidationError(
                        "Invalid Contact Discovery query plan"
                    ) from None
                except Exception as error:
                    stats.query_validation_outcome = "not_validated"
                    observability.event(
                        "engagement_contact_query_generation_failed",
                        validation_outcome="not_validated",
                        error_type=type(error).__name__,
                        duration_ms=int((perf_counter() - started) * 1000),
                        **metadata,
                    )
                    raise
                stats.generated_query_count = query_count
                stats.validated_query_count = len(queries)
                stats.query_validation_outcome = "valid"
                observability.event(
                    "engagement_contact_query_generation_completed",
                    validation_outcome="valid",
                    generated_query_count=query_count,
                    duration_ms=int((perf_counter() - started) * 1000),
                    **metadata,
                )
                if observability.capture_io:
                    with observability.span(
                        "engagement.contact_query_plan",
                        query_plan=json.dumps(
                            [
                                {
                                    "priority": item.priority,
                                    "query": trace_text(item.query, 500),
                                    "target_role_refs": item.target_role_refs[:60],
                                    "reason": trace_text(item.reason, 240),
                                }
                                for item in queries
                            ],
                            ensure_ascii=False,
                        ),
                    ):
                        pass
                stats.complete("query_generation")
                return queries
        finally:
            stats.query_generation_duration_ms = int((perf_counter() - started) * 1000)

    async def _search_sources(
        self,
        queries: list[ContactSearchQuery],
        context: _Context,
        stats: ContactDiscoveryStats,
    ) -> list[str]:
        settings = self._settings
        limit = min(
            settings.contact_discovery_results_per_query,
            settings.web_search_max_results,
        )
        page_limit = min(
            settings.contact_discovery_max_candidates,
            settings.web_search_max_total_results,
        )
        observability = get_observability()
        capture_io = observability.capture_io
        diagnostics: list[SearchDiagnostic] = []
        selected_positions: dict[str, tuple[int, int, int]] = {}
        results_by_query: list[tuple[int, Iterator[tuple[int, SearchResult]]]] = []
        executed = 0
        started = perf_counter()
        accepted_urls: set[str] = set()
        sources: dict[str, tuple[int, int, SearchResult]] = {}
        selected: list[SearchResult] = []
        completed = False
        try:
            try:
                for item in queries:
                    diagnostic = None
                    if capture_io:
                        diagnostic = SearchDiagnostic(item.priority, item.query)
                        diagnostics.append(diagnostic)
                    with observability.context(
                        contact_query_priority=str(item.priority)
                    ):
                        try:
                            async with asyncio.timeout(_SEARCH_TIMEOUT_SECONDS):
                                executed += 1
                                response = await self._search.search(
                                    item.query, limit=limit
                                )
                        except TimeoutError as error:
                            raise WebSearchTimeoutError(
                                "Contact Discovery search timed out"
                            ) from error
                        except asyncio.CancelledError:
                            if diagnostic is not None:
                                diagnostic.outcome = "cancelled"
                            raise
                    if diagnostic is not None:
                        diagnostic.record_results(response.results)
                    eligible_results: list[tuple[int, SearchResult]] = []
                    stats.search_result_count += len(response.results)
                    considered = response.results[:limit]
                    stats.considered_search_result_count += len(considered)
                    for rank, result in enumerate(considered, start=1):
                        url = public_source_url(result.url)
                        if url is None:
                            stats.invalid_search_url_count += 1
                            continue
                        eligible_results.append(
                            (rank, result.model_copy(update={"url": url}))
                        )
                        accepted_urls.add(source_url_key(url))
                    results_by_query.append((item.priority, iter(eligible_results)))
            finally:
                stats.executed_query_count += executed
                stats.unique_eligible_source_count = len(accepted_urls)
                stats.duplicate_search_url_count = (
                    stats.considered_search_result_count
                    - stats.invalid_search_url_count
                    - len(accepted_urls)
                )
                observability.event(
                    "engagement_contact_queries_executed",
                    query_execution_count=executed,
                )

            # Give each prioritized query its next distinct source before taking
            # another source from an earlier query.
            while len(sources) < len(accepted_urls):
                before = len(sources)
                for priority, results in results_by_query:
                    for rank, result in results:
                        key = source_url_key(result.url)
                        if key not in sources:
                            sources[key] = (priority, rank, result)
                            break
                if len(sources) == before:
                    break
            ordered = await rank_contact_sources(
                [result for _, _, result in sources.values()],
                company_name=context.company_name,
                domain=context.domain,
                roles=context.roles_by_ref.values(),
                source_limit=page_limit,
                provider=self._source_ranking,
                timeout_seconds=settings.contact_discovery_source_ranking_timeout_seconds,
                observability=observability,
            )
            selected = ordered[:page_limit]
            if capture_io:
                for index, result in enumerate(selected, start=1):
                    key = source_url_key(result.url)
                    priority, rank, _ = sources[key]
                    selected_positions[key] = (priority, rank, index)
            completed = True
            return [result.url for result in selected]
        finally:
            stats.selected_source_count = len(selected)
            if completed:
                stats.complete("source_discovery")
            stats.source_discovery_duration_ms = int((perf_counter() - started) * 1000)
            seen_result_urls: set[str] = set()
            for diagnostic in diagnostics:
                diagnostic.emit(
                    observability,
                    result_limit=limit,
                    selected=selected_positions,
                    selection_completed=completed,
                    seen_urls=seen_result_urls,
                )

    async def _discover(
        self, context: _Context, stats: ContactDiscoveryStats
    ) -> list[GroundedContactCandidate]:
        accepted: list[GroundedContactCandidate] = []
        seen_urls: set[str] = set()
        row_limit = min(
            self._settings.contact_discovery_max_candidates, MAX_CANDIDATES_PER_PAGE
        )
        queries = await self._generate_queries(context, stats)
        stats.start("source_discovery")
        sources = await self._search_sources(queries, context, stats)
        observability = get_observability()
        for source_index, url in enumerate(sources, start=1):
            with observe_source(observability, source_index, url) as diagnostic:
                await self._discover_source(
                    context, stats, url, row_limit, seen_urls, accepted, diagnostic
                )
        stats.complete("fetching")
        stats.complete("extraction")
        stats.complete("grounding")
        return accepted

    async def _discover_source(
        self,
        context: _Context,
        stats: ContactDiscoveryStats,
        url: str,
        row_limit: int,
        seen_urls: set[str],
        accepted: list[GroundedContactCandidate],
        diagnostic: SourceDiagnostic | None,
    ) -> None:
        stats.start("fetching")
        stats.fetch_attempt_count += 1
        fetch_started = perf_counter()
        try:
            page = await self._fetch.fetch(url)
        except WebFetchSourceError as error:
            stats.failed_fetch_count += 1
            stats.unavailable_source_count += 1
            if isinstance(error, (WebFetchUnsupportedContentError, WebFetchEmptyContentError)):
                stats.unsupported_or_empty_count += 1
            if diagnostic is not None:
                diagnostic.fetch_outcome = "unavailable"
                diagnostic.error_type = type(error).__name__
                if isinstance(error, WebFetchHttpError):
                    diagnostic.http_status = error.status_code
                    diagnostic.source_rejection_reason = f"http_{error.status_code}"
                elif isinstance(error, (WebFetchTimeoutError, WebFetchNetworkError)):
                    diagnostic.source_rejection_reason = error.category
                else:
                    diagnostic.source_rejection_reason = type(error).__name__
            return
        except Exception:
            stats.failed_fetch_count += 1
            raise
        finally:
            stats.fetch_duration_ms += int((perf_counter() - fetch_started) * 1000)
        if diagnostic is not None:
            diagnostic.fetch_outcome = "fetched"
            diagnostic.final_url = page.final_url or page.url
            diagnostic.fetched_content_chars = len(page.content)
        stats.fetched_page_count += 1
        content_truncated = page.truncated or len(page.content) > _MAX_PAGE_CHARS
        stats.truncated_page_count += int(content_truncated)
        if diagnostic is not None:
            diagnostic.content_truncated = content_truncated
        final_url = public_source_url(page.final_url or page.url)
        content = page.content[:_MAX_PAGE_CHARS]
        if not final_url:
            stats.invalid_final_url_count += 1
            if diagnostic is not None:
                diagnostic.processing_outcome = "invalid_final_url"
                diagnostic.source_rejection_reason = "invalid_final_url"
            return
        if not content.strip():
            stats.unsupported_or_empty_count += 1
            if diagnostic is not None:
                diagnostic.processing_outcome = "empty_content"
                diagnostic.source_rejection_reason = "empty_content"
            return
        key = source_url_key(final_url)
        if key in seen_urls:
            stats.duplicate_final_url_count += 1
            if diagnostic is not None:
                diagnostic.processing_outcome = "duplicate_final_url"
                diagnostic.source_rejection_reason = "duplicate_final_url"
            return
        seen_urls.add(key)
        if not content_truncated:
            rejection_reason = technical_placeholder_reason(content)
            if rejection_reason is not None:
                stats.unsupported_or_empty_count += 1
                if diagnostic is not None:
                    diagnostic.processing_outcome = "technical_placeholder"
                    diagnostic.source_rejection_reason = rejection_reason
                return
        stats.extraction_eligible_page_count += 1
        stats.start("extraction")
        if diagnostic is not None:
            diagnostic.processing_outcome = "extraction"
            diagnostic.extraction_input_chars = len(content)
            diagnostic.record_extraction_input(content, final_url, page.title)
        findings = await self._extract(
            context, content, row_limit, source_url=final_url, page_title=page.title, stats=stats
        )
        stats.start("grounding")
        if diagnostic is not None:
            diagnostic.processing_outcome = "grounding"
            diagnostic.extracted_count = len(findings.contacts)
        for finding in findings.contacts:
            grounding = GroundingDiagnostic() if diagnostic is not None else None
            candidate, rejection_reason = self._ground_finding(
                finding,
                context,
                stats,
                final_url,
                content,
                page.title,
                content_truncated,
                grounding,
            )
            if diagnostic is not None:
                diagnostic.record_contact(
                    finding, candidate, rejection_reason, grounding
                )
            if candidate:
                accepted.append(candidate)
                stats.grounded_candidate_count += 1
        if diagnostic is not None:
            diagnostic.processing_outcome = "completed"

    def _ground_finding(
        self,
        finding: ContactFinding,
        context: _Context,
        stats: ContactDiscoveryStats,
        source_url: str,
        content: str,
        page_title: str | None,
        content_truncated: bool,
        grounding: GroundingDiagnostic | None = None,
    ) -> tuple[GroundedContactCandidate | None, str | None]:
        stats.evaluated_candidate_count += 1
        role = context.roles_by_ref.get(finding.matched_target_role_ref or "")
        if role is None:
            stats.invalid_role_reference_count += 1
            if grounding is not None:
                grounding.reason_code = "invalid_target_role_reference"
            get_observability().event(
                "engagement_contact_candidate_rejected",
                rejection_stage="target_role_reference",
            )
            return None, "invalid_target_role_reference"
        reason = finding.reason or ""
        if not reason.strip() or "\x00" in reason:
            stats.invalid_discovery_reason_count += 1
            if grounding is not None:
                grounding.reason_code = "invalid_discovery_reason"
            get_observability().event(
                "engagement_contact_candidate_rejected",
                rejection_stage="discovery_reason",
            )
            return None, "invalid_discovery_reason"
        grounding_started = perf_counter()
        try:
            candidate = ground_contact(
                finding,
                company_name=context.company_name,
                domain=context.domain,
                role=role,
                source_url=source_url,
                content=content,
                page_title=page_title,
                content_truncated=content_truncated,
                diagnostics=grounding,
            )
        finally:
            stats.grounding_duration_ms += int(
                (perf_counter() - grounding_started) * 1000
            )
        if not candidate:
            stats.factual_grounding_rejection_count += 1
            get_observability().event(
                "engagement_contact_candidate_rejected", rejection_stage="factual_grounding"
            )
        return candidate, "factual_grounding" if candidate is None else None

    async def _extract(
        self,
        context: _Context,
        content: str,
        limit: int,
        *,
        source_url: str,
        page_title: str | None,
        stats: ContactDiscoveryStats,
    ) -> ContactFindings:
        started = perf_counter()
        stats.extraction_operation_count += 1
        try:
            with get_observability().context(
                prompt_name=CONTACT_EXTRACTION_PROMPT.name,
                prompt_version=CONTACT_EXTRACTION_PROMPT.version,
                provider=getattr(self._extraction, "provider", None),
                model=getattr(self._extraction, "model", None),
                reasoning_effort=getattr(self._extraction, "reasoning_effort", None),
            ):
                try:
                    async with asyncio.timeout(_EXTRACTION_TIMEOUT_SECONDS):
                        response = await self._extraction.generate_structured(
                            system_prompt=contact_extraction_system_prompt(),
                            user_prompt=contact_extraction_user_prompt(
                                context.prompt_context,
                                source_url=source_url,
                                page_title=page_title,
                                content=content,
                                limit=limit,
                            ),
                            response_model=ContactFindings,
                        )
                except Exception:
                    stats.failed_extraction_count += 1
                    raise
                try:
                    findings = ContactFindings.model_validate(
                        response.model_dump()
                        if isinstance(response, BaseModel)
                        else response
                    )
                except ValidationError:
                    stats.failed_extraction_count += 1
                    raise EngagementValidationError(
                        "Invalid Contact Discovery extraction output"
                    ) from None
                if len(findings.contacts) > limit:
                    stats.failed_extraction_count += 1
                    raise EngagementValidationError(
                        "Contact Discovery extraction exceeded the candidate limit"
                    )
                stats.successful_extraction_count += 1
                stats.extracted_candidate_count += len(findings.contacts)
                stats.zero_candidate_page_count += int(not findings.contacts)
                return findings
        finally:
            stats.extraction_duration_ms += int((perf_counter() - started) * 1000)


def _validate_query_plan(
    plan: ContactQueryPlan, role_refs: set[str], max_queries: int
) -> list[ContactSearchQuery]:
    if len(plan.queries) > max_queries:
        raise EngagementValidationError("Contact Discovery query budget exceeded")
    priorities: set[int] = set()
    query_keys: set[str] = set()
    for item in plan.queries:
        refs = set(item.target_role_refs)
        if len(refs) != len(item.target_role_refs) or not refs <= role_refs:
            raise EngagementValidationError(
                "Invalid Contact Discovery query role references"
            )
        if item.priority in priorities:
            raise EngagementValidationError(
                "Duplicate Contact Discovery query priority"
            )
        key = compact(normalize("NFKC", item.query)).casefold()
        if key in query_keys or not item.query.isprintable():
            raise EngagementValidationError(
                "Duplicate or invalid Contact Discovery query text"
            )
        priorities.add(item.priority)
        query_keys.add(key)
    return sorted(plan.queries, key=lambda item: item.priority)


def _project_context(strategy: EngagementStrategy) -> _Context:
    target = strategy.engagement_target
    observation = target.exploration_company
    campaign = target.engagement_run.engagement
    company = observation.company
    if observation.run.exploration_id != campaign.exploration_id:
        raise EngagementOwnershipError(
            "Contact Discovery company belongs to another Exploration"
        )
    hypotheses = sorted(
        (link.exploration_hypothesis for link in strategy.hypothesis_associations),
        key=lambda item: item.id,
    )
    if any(item.exploration_company_id != observation.id for item in hypotheses):
        raise EngagementOwnershipError("Strategy Hypotheses belong to another company")
    selected_ids = {
        link.exploration_hypothesis_id for link in target.hypothesis_associations
    }
    if any(item.id not in selected_ids for item in hypotheses):
        raise EngagementOwnershipError(
            "Strategy Hypotheses are not selected for this Target"
        )
    name = compact(company.name or "")
    try:
        domain = normalize_domain(company.domain or company.website)
        if domain:
            domain = domain.removesuffix(".")
        roles = require_usable_target_roles(strategy.target_roles)
    except ContactDiscoveryTargetRolesRequiredError:
        raise
    except ValueError:
        raise EngagementValidationError(
            "Invalid Contact Discovery company or role context"
        ) from None
    if (
        not name
        or len(name) > 255
        or (domain and not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain))
    ):
        raise EngagementValidationError("Invalid Contact Discovery company identity")
    hypothesis_context = [
        {
            "statement": hypothesis.statement[:500],
            "facts": [
                {
                    "statement": fact.statement[:500],
                    "supporting_claims": [
                        evidence.claim[:300]
                        for evidence in sorted(fact.evidence, key=lambda item: item.id)[
                            :2
                        ]
                    ],
                }
                for fact in sorted(hypothesis.facts, key=lambda item: item.id)[:3]
            ],
        }
        for hypothesis in hypotheses[:5]
    ]
    company_context = {
        "name": name,
        "domain": domain,
        "industry": company.industry,
        "country": company.country,
        "state": company.state,
        "city": company.city,
    }
    strategy_context = {
        "name": strategy.name,
        "value_proposition": strategy.value_proposition[:1000],
        "outreach_angle": strategy.outreach_angle[:1000],
        "commercial_rationale": (strategy.reasoning or "")[:1000] or None,
    }
    roles_by_ref = {f"r{index}": role for index, role in enumerate(roles, start=1)}
    target_roles = [
        {"ref": ref, **role.model_dump()} for ref, role in roles_by_ref.items()
    ]
    query_context = {
        "company": {**company_context, "employee_number": company.employee_number},
        "strategy": strategy_context,
        "target_roles": target_roles,
    }
    return _Context(
        name,
        domain,
        roles_by_ref,
        {
            "campaign": campaign.name,
            "company": company_context,
            "strategy": {
                **strategy_context,
                "target_roles": target_roles,
                "hypotheses": hypothesis_context,
            },
        },
        query_context,
        {
            **query_context,
            "strategy": {
                **strategy_context,
                "business_context": campaign.exploration.business_context,
            },
        },
    )


def create_configured_engagement_contact_discovery_service(
    session: AsyncSession, settings: Settings | None = None
) -> EngagementContactDiscoveryService:
    settings = settings or get_settings()
    registry = LLMRegistry(settings)
    return EngagementContactDiscoveryService(
        session,
        search=create_web_search_tool(settings, capture_results=False),
        fetch=create_web_fetch_tool(settings, capture_urls=False),
        extraction=InstrumentedLLMProvider(
            registry.for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY),
        ),
        query_generation=InstrumentedLLMProvider(
            registry.for_role(LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION),
        ),
        ranking=InstrumentedLLMProvider(
            registry.for_role(LLMRole.ENGAGEMENT_CONTACT_RANKING),
        ),
        source_ranking=InstrumentedLLMProvider(
            registry.for_role(LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING),
        ),
        settings=settings,
    )
