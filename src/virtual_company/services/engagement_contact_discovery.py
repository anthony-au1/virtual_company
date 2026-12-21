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
from virtual_company.services.engagement_contact_matching import (
    GroundedContactCandidate,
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
from virtual_company.tools.registry import create_web_fetch_tool, create_web_search_tool
from virtual_company.tools.web_fetch import (
    WebFetchEmptyContentError,
    WebFetchHttpError,
    WebFetchInvalidUrlError,
    WebFetchResponseTooLargeError,
    WebFetchSsrfError,
    WebFetchTool,
    WebFetchUnsupportedContentError,
)
from virtual_company.tools.web_search import WebSearchTimeoutError, WebSearchTool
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
    ContactFindings,
    ContactQueryPlan,
    ContactSearchQuery,
)

_QUERY_GENERATION_TIMEOUT_SECONDS = 30
_SEARCH_TIMEOUT_SECONDS = 30
_EXTRACTION_TIMEOUT_SECONDS = 60
_MAX_PAGE_CHARS = 15_000
_SOURCE_UNAVAILABLE = (
    WebFetchEmptyContentError,
    WebFetchInvalidUrlError,
    WebFetchResponseTooLargeError,
    WebFetchSsrfError,
    WebFetchUnsupportedContentError,
)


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
        with observability.context(
            engagement_strategy_id=str(strategy_id),
            engagement_contact_discovery_run_id=str(discovery_run_id),
        ):
            observability.event("engagement_contact_discovery_started")
            try:
                context = await self._load_context(strategy_id, discovery_run_id)
                eligible = deduplicate_contacts(await self._discover(context))
                batch = await select_ranked_contacts(
                    eligible,
                    context.ranking_context,
                    provider=self._ranking,
                    max_contacts=self._settings.contact_discovery_max_contacts,
                )
                batch = [
                    contact.model_copy(update={"rank": rank})
                    for rank, contact in enumerate(batch, start=1)
                ]
                contacts = await self._persist(
                    strategy_id, discovery_run_id, batch, execution_id
                )
            except Exception as error:
                observability.event(
                    "engagement_contact_discovery_failed",
                    error_type=type(error).__name__,
                )
                raise
            observability.event(
                "engagement_contact_discovery_finished", contact_count=len(contacts)
            )
            return contacts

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

    async def _generate_queries(self, context: _Context) -> list[ContactSearchQuery]:
        max_queries = self._settings.contact_discovery_max_queries
        observability = get_observability()
        metadata = {
            "provider": getattr(self._query_generation, "provider", None),
            "model": getattr(self._query_generation, "model", None),
            "max_queries": max_queries,
        }
        started = perf_counter()
        query_count = None
        with observability.context(
            prompt_name=CONTACT_QUERY_GENERATION_PROMPT.name,
            prompt_version=CONTACT_QUERY_GENERATION_PROMPT.version,
            reasoning_effort=getattr(self._query_generation, "reasoning_effort", None),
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
                observability.event(
                    "engagement_contact_query_generation_failed",
                    validation_outcome="not_validated",
                    error_type=type(error).__name__,
                    duration_ms=int((perf_counter() - started) * 1000),
                    **metadata,
                )
                raise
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
                        [item.model_dump() for item in queries], ensure_ascii=False
                    ),
                ):
                    pass
        return queries

    async def _search_sources(self, queries: list[ContactSearchQuery]) -> list[str]:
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
        results_by_query: list[Iterator[str]] = []
        executed = 0
        try:
            for item in queries:
                with observability.context(contact_query_priority=str(item.priority)):
                    try:
                        async with asyncio.timeout(_SEARCH_TIMEOUT_SECONDS):
                            executed += 1
                            response = await self._search.search(item.query, limit=limit)
                    except TimeoutError as error:
                        raise WebSearchTimeoutError(
                            "Contact Discovery search timed out"
                        ) from error
                results_by_query.append(
                    iter(
                        [
                            url
                            for result in response.results[:limit]
                            if (url := public_source_url(result.url)) is not None
                        ]
                    )
                )
        finally:
            observability.event(
                "engagement_contact_queries_executed", query_execution_count=executed
            )

        # Give each prioritized query its next distinct source before taking
        # another source from an earlier query.
        sources: dict[str, str] = {}
        while len(sources) < page_limit:
            before = len(sources)
            for results in results_by_query:
                for url in results:
                    key = source_url_key(url)
                    if key not in sources:
                        sources[key] = url
                        break
                if len(sources) == page_limit:
                    return list(sources.values())
            if len(sources) == before:
                break
        return list(sources.values())

    async def _discover(self, context: _Context) -> list[GroundedContactCandidate]:
        accepted: list[GroundedContactCandidate] = []
        seen_urls: set[str] = set()
        row_limit = min(
            self._settings.contact_discovery_max_candidates, MAX_CANDIDATES_PER_PAGE
        )
        queries = await self._generate_queries(context)
        for url in await self._search_sources(queries):
            try:
                page = await self._fetch.fetch(url)
            except _SOURCE_UNAVAILABLE:
                continue
            except WebFetchHttpError as error:
                if error.status_code in {401, 403, 404, 410, 451}:
                    continue
                raise
            final_url = public_source_url(page.final_url or page.url)
            content = page.content[:_MAX_PAGE_CHARS]
            if not final_url or not content.strip():
                continue
            key = source_url_key(final_url)
            if key in seen_urls:
                continue
            seen_urls.add(key)
            findings = await self._extract(
                context, content, row_limit, source_url=final_url
            )
            for finding in findings.contacts:
                role = context.roles_by_ref.get(finding.matched_target_role_ref or "")
                if role is None:
                    get_observability().event(
                        "engagement_contact_candidate_rejected",
                        rejection_stage="target_role_reference",
                    )
                    continue
                reason = finding.reason or ""
                if not reason.strip() or "\x00" in reason:
                    get_observability().event(
                        "engagement_contact_candidate_rejected",
                        rejection_stage="discovery_reason",
                    )
                    continue
                candidate = ground_contact(
                    finding,
                    company_name=context.company_name,
                    domain=context.domain,
                    role=role,
                    source_url=final_url,
                    content=content,
                    page_title=page.title,
                    content_truncated=page.truncated
                    or len(page.content) > _MAX_PAGE_CHARS,
                )
                if candidate:
                    accepted.append(candidate)
                else:
                    get_observability().event(
                        "engagement_contact_candidate_rejected",
                        rejection_stage="factual_grounding",
                    )
        return accepted

    async def _extract(
        self, context: _Context, content: str, limit: int, *, source_url: str
    ) -> ContactFindings:
        with get_observability().context(
            prompt_name=CONTACT_EXTRACTION_PROMPT.name,
            prompt_version=CONTACT_EXTRACTION_PROMPT.version,
            provider=getattr(self._extraction, "provider", None),
            model=getattr(self._extraction, "model", None),
            reasoning_effort=getattr(self._extraction, "reasoning_effort", None),
        ):
            async with asyncio.timeout(_EXTRACTION_TIMEOUT_SECONDS):
                response = await self._extraction.generate_structured(
                    system_prompt=contact_extraction_system_prompt(),
                    user_prompt=contact_extraction_user_prompt(
                        context.prompt_context,
                        source_url=source_url,
                        content=content,
                        limit=limit,
                    ),
                    response_model=ContactFindings,
                )
        try:
            findings = ContactFindings.model_validate(
                response.model_dump() if isinstance(response, BaseModel) else response
            )
        except ValidationError:
            raise EngagementValidationError(
                "Invalid Contact Discovery extraction output"
            ) from None
        if len(findings.contacts) > limit:
            raise EngagementValidationError(
                "Contact Discovery extraction exceeded the candidate limit"
            )
        return findings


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
            raise EngagementValidationError("Duplicate Contact Discovery query priority")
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
            capture_io=False,
        ),
        query_generation=InstrumentedLLMProvider(
            registry.for_role(LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION),
            capture_io=False,
        ),
        ranking=InstrumentedLLMProvider(
            registry.for_role(LLMRole.ENGAGEMENT_CONTACT_RANKING),
            capture_io=False,
        ),
        settings=settings,
    )
