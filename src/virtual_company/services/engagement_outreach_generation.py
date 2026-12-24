"""Generate evidence-grounded Outreach Drafts for selected discovered contacts."""

from __future__ import annotations

import asyncio
import json
from contextlib import nullcontext
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.config import Settings, get_settings
from virtual_company.db.models import (
    EngagementContact,
    EngagementOutreachDraft,
    EngagementStrategy,
    ExplorationEvidence,
    ExplorationFact,
    ExplorationHypothesis,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryRunStatus,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementStrategyStatus,
    EngagementValidationError,
    OutreachChannel,
    OutreachMessageType,
)
from virtual_company.domain.engagement.dtos import (
    OutreachDraftCreate,
    OutreachDraftFailure,
    OutreachDraftProjection,
    OutreachGenerationBatchResult,
    OutreachGenerationContactResult,
    OutreachGenerationRequest,
)
from virtual_company.llm import (
    InstrumentedLLMProvider,
    LLMProvider,
    LLMRegistry,
    LLMRole,
)
from virtual_company.observability import get_observability
from virtual_company.repositories.engagement_contact import EngagementContactRepository
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)
from virtual_company.workflows.engagement.prompts import (
    GENERATE_ENGAGEMENT_OUTREACH_DRAFT_PROMPT,
    generate_engagement_outreach_draft_system_prompt,
    generate_engagement_outreach_draft_user_prompt,
)
from virtual_company.workflows.engagement.schemas import (
    EngagementOutreachDraftOutput,
)

_MAX_CONTEXT_CHARS = 24_000
_MAX_STRING_CHARS = 2_000


def _short(value: str | None, limit: int = _MAX_STRING_CHARS) -> str | None:
    if value is None:
        return None
    return value[:limit]


def _evidence_context(evidence: ExplorationEvidence) -> dict[str, str | None]:
    return {
        "claim": _short(evidence.claim),
        "excerpt": _short(evidence.supporting_excerpt),
        "source_title": _short(evidence.source_title, 300),
        "source_url": _short(evidence.source_url, 1_000),
    }


def _fact_context(fact: ExplorationFact) -> dict[str, object]:
    evidence = sorted(fact.evidence, key=lambda item: str(item.id))[:3]
    return {
        "statement": _short(fact.statement),
        "evidence": [_evidence_context(item) for item in evidence],
    }


def _hypothesis_context(hypothesis: ExplorationHypothesis) -> dict[str, object]:
    facts = sorted(hypothesis.facts, key=lambda item: str(item.id))[:5]
    return {
        "statement": _short(hypothesis.statement),
        "supporting_facts": [_fact_context(fact) for fact in facts],
    }


def _strategy_context(strategy: EngagementStrategy) -> dict[str, object]:
    target = strategy.engagement_target
    observation = target.exploration_company
    company = observation.company
    run = target.engagement_run
    engagement = run.engagement
    exploration = engagement.exploration
    hypotheses = sorted(
        (
            association.exploration_hypothesis
            for association in strategy.hypothesis_associations
        ),
        key=lambda item: str(item.id),
    )[:8]
    return {
        "approved_strategy": {
            "name": _short(strategy.name, 255),
            "value_proposition": _short(strategy.value_proposition),
            "outreach_angle": _short(strategy.outreach_angle),
            "target_roles": strategy.target_roles[:10],
            "reasoning": _short(strategy.reasoning),
        },
        "engagement": {
            "campaign_name": _short(engagement.name, 255),
            "campaign_description": _short(engagement.description),
        },
        "exploration": {
            "name": _short(exploration.name, 255),
            "business_context": _short(exploration.business_context),
        },
        "company": {
            "name": _short(company.name, 255),
            "website": _short(company.website, 1_000),
            "domain": _short(company.domain, 300),
            "industry": _short(company.industry, 300),
            "country": _short(company.country, 100),
            "state": _short(company.state, 100),
            "city": _short(company.city, 100),
            "employee_number": company.employee_number,
        },
        "selected_hypotheses": [_hypothesis_context(item) for item in hypotheses],
    }


def _contact_context(contact: EngagementContact) -> dict[str, object]:
    sources = [
        {
            "url": _short(str(source.get("url", "")), 1_000),
            "description": _short(str(source.get("description", "")), 500),
        }
        for source in (contact.source_urls or [])[:5]
    ]
    return {
        "full_name": contact.full_name,
        "job_title": contact.job_title,
        "company_name": contact.company_name,
        "email": contact.email,
        "linkedin_url": contact.linkedin_url,
        "verification_status": contact.verification_status,
        "discovery_relevance": _short(contact.discovery_reason),
        "source_attributions": sources,
    }


def _draft_projection(
    draft: EngagementOutreachDraft,
    request: OutreachGenerationRequest,
) -> OutreachDraftProjection:
    return OutreachDraftProjection(
        id=draft.id,
        contact_id=draft.engagement_contact_id,
        contact_discovery_run_id=request.contact_discovery_run_id,
        message_type=request.message_type,
        channel=request.channel,
        subject=draft.subject,
        body=draft.body,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


def _bounded_prompt_context(
    strategy: EngagementStrategy,
    contact: EngagementContact,
    message_type: OutreachMessageType,
    channel: OutreachChannel,
    previous_initial: EngagementOutreachDraft | None = None,
) -> dict[str, object]:
    context: dict[str, object] = {
        "contact": _contact_context(contact),
        **_strategy_context(strategy),
        "request": {"message_type": message_type.value, "channel": channel.value},
    }
    if message_type is OutreachMessageType.FOLLOW_UP:
        if previous_initial is None:
            raise ValueError("FOLLOW_UP context requires a matching INITIAL draft")
        context["previous_outreach_draft"] = {
            "message_type": OutreachMessageType.INITIAL.value,
            "channel": channel.value,
            "subject": previous_initial.subject,
            "body": previous_initial.body,
        }
    hypotheses = context["selected_hypotheses"]
    assert isinstance(hypotheses, list)

    def context_size() -> int:
        return len(json.dumps(context, ensure_ascii=False))

    if context_size() > _MAX_CONTEXT_CHARS:
        for hypothesis in reversed(hypotheses):
            if not isinstance(hypothesis, dict):
                continue
            facts = hypothesis.get("supporting_facts")
            if not isinstance(facts, list):
                continue
            while facts and context_size() > _MAX_CONTEXT_CHARS:
                facts.pop()
            if context_size() <= _MAX_CONTEXT_CHARS:
                return context

    while hypotheses and context_size() > _MAX_CONTEXT_CHARS:
        hypotheses.pop()
    if context_size() > _MAX_CONTEXT_CHARS:
        raise ValueError("Outreach context exceeds the configured size bound")
    return context


class EngagementOutreachGenerationService:
    """Generate independent drafts with bounded provider concurrency."""

    def __init__(
        self,
        session: AsyncSession,
        provider: LLMProvider,
        *,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._provider = provider
        self._settings = settings or get_settings()
        self._contacts = EngagementContactRepository(session)
        self._strategies = EngagementStrategyRepository(session)

    async def generate(
        self,
        request: OutreachGenerationRequest,
        *,
        engagement_id: UUID | None = None,
        engagement_run_id: UUID | None = None,
        strategy_id: UUID | None = None,
    ) -> OutreachGenerationBatchResult:
        """Validate the complete batch, generate independently, and persist successes."""
        if (
            len(request.contact_ids)
            > self._settings.engagement_outreach_generation_max_contacts
        ):
            raise EngagementValidationError(
                "Contact selection exceeds the configured batch limit"
            )

        async with self._session.begin():
            if (engagement_id is None) != (engagement_run_id is None):
                raise ValueError("Both parent identifiers must be provided together")
            discovery_run = await self._contacts.get_discovery_run(
                request.contact_discovery_run_id
            )
            if discovery_run is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            if discovery_run.status != ContactDiscoveryRunStatus.COMPLETED.value:
                raise EngagementConflictError(
                    "Outreach generation requires a completed Contact Discovery Run"
                )
            expected_strategy_id = strategy_id or discovery_run.engagement_strategy_id
            if discovery_run.engagement_strategy_id != expected_strategy_id:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            if engagement_id is not None and engagement_run_id is not None:
                if not await self._strategies.exists_for_run(
                    expected_strategy_id, engagement_run_id, engagement_id
                ):
                    raise EngagementNotFoundError("Engagement Strategy not found")
            elif strategy_id is not None:
                strategy = await self._strategies.get_by_id(strategy_id)
                if strategy is None:
                    raise EngagementNotFoundError("Engagement Strategy not found")
            strategy = await self._strategies.get_discovery_context(
                expected_strategy_id
            )
            if strategy is None:
                raise EngagementNotFoundError("Engagement Strategy not found")
            if strategy.status != EngagementStrategyStatus.APPROVED.value:
                raise EngagementConflictError(
                    "Outreach generation requires an approved Strategy"
                )
            contacts = await self._contacts.get_contacts_for_run_ids(
                request.contact_discovery_run_id, request.contact_ids
            )
            by_id = {contact.id: contact for contact in contacts}
            if set(by_id) != set(request.contact_ids):
                raise EngagementOwnershipError(
                    "Every selected contact must belong to the specified Contact Discovery Run"
                )
            initial_by_contact: dict[UUID, EngagementOutreachDraft] = {}
            selected_initial_ids: dict[UUID, UUID] = {}
            if request.message_type is OutreachMessageType.FOLLOW_UP:
                initial_drafts = (
                    await self._contacts.get_latest_initial_drafts_for_contacts(
                        request.contact_discovery_run_id,
                        request.contact_ids,
                        request.channel,
                    )
                )
                initial_by_contact = {
                    draft.engagement_contact_id: draft for draft in initial_drafts
                }
                selected_initial_ids = {
                    contact_id: draft.id
                    for contact_id, draft in initial_by_contact.items()
                }
            prepared: dict[UUID, dict[str, object]] = {}
            pre_generation_failures: dict[UUID, OutreachGenerationContactResult] = {}
            for contact_id in request.contact_ids:
                previous_initial = initial_by_contact.get(contact_id)
                if (
                    request.message_type is OutreachMessageType.FOLLOW_UP
                    and previous_initial is None
                ):
                    pre_generation_failures[contact_id] = _failure(
                        contact_id,
                        "missing_initial_draft",
                        channel=request.channel,
                    )
                    continue
                try:
                    prepared[contact_id] = _bounded_prompt_context(
                        strategy,
                        by_id[contact_id],
                        request.message_type,
                        request.channel,
                        previous_initial=previous_initial,
                    )
                except ValueError:
                    if request.message_type is not OutreachMessageType.FOLLOW_UP:
                        raise
                    pre_generation_failures[contact_id] = _failure(
                        contact_id, "context_too_large"
                    )

        semaphore = asyncio.Semaphore(
            self._settings.engagement_outreach_generation_concurrency
        )

        async def generate_one(
            contact_id: UUID,
        ) -> EngagementOutreachDraftOutput | OutreachGenerationContactResult:
            async with semaphore:
                try:
                    async with asyncio.timeout(
                        self._settings.engagement_outreach_generation_timeout_seconds
                    ):
                        observability_scope = nullcontext()
                        if request.message_type is OutreachMessageType.FOLLOW_UP:
                            observability_scope = get_observability().context(
                                engagement_contact_id=str(contact_id),
                                engagement_outreach_channel=request.channel.value,
                                engagement_outreach_message_type=request.message_type.value,
                                engagement_outreach_initial_draft_id=str(
                                    selected_initial_ids[contact_id]
                                ),
                            )
                        with observability_scope:
                            response = await self._provider.generate_structured(
                                system_prompt=generate_engagement_outreach_draft_system_prompt(),
                                user_prompt=generate_engagement_outreach_draft_user_prompt(
                                    prepared[contact_id]
                                ),
                                response_model=EngagementOutreachDraftOutput,
                            )
                except asyncio.CancelledError:
                    raise
                except TimeoutError:
                    return _failure(contact_id, "timeout")
                except Exception:  # noqa: BLE001 - provider details are intentionally private
                    return _failure(contact_id, "provider_error")
                try:
                    output = EngagementOutreachDraftOutput.model_validate(response)
                    if request.channel is OutreachChannel.EMAIL and not output.subject:
                        raise ValueError("EMAIL output requires a subject")
                    if (
                        request.channel is OutreachChannel.LINKEDIN
                        and output.subject is not None
                    ):
                        raise ValueError("LINKEDIN output must not contain a subject")
                    return output
                except asyncio.CancelledError:
                    raise
                except (ValidationError, ValueError, TypeError):
                    return _failure(contact_id, "invalid_output")

        eligible_contact_ids = list(prepared)
        generated = await asyncio.gather(
            *(generate_one(contact_id) for contact_id in eligible_contact_ids)
        )
        generated_by_contact = dict(zip(eligible_contact_ids, generated, strict=True))
        results: list[OutreachGenerationContactResult] = []
        drafts: list[OutreachDraftProjection] = []
        failures: list[OutreachDraftFailure] = []
        for contact_id in request.contact_ids:
            item = pre_generation_failures.get(contact_id)
            if item is None:
                item = generated_by_contact[contact_id]
            if isinstance(item, OutreachGenerationContactResult):
                results.append(item)
                failures.append(
                    OutreachDraftFailure(
                        contact_id=contact_id,
                        error_category=item.error_category or "generation_error",
                        error=item.error_message
                        or "Draft generation could not be completed.",
                    )
                )
                continue
            draft_projection: OutreachDraftProjection | None = None
            try:
                async with self._session.begin():
                    run = await self._contacts.get_discovery_run_for_update(
                        request.contact_discovery_run_id
                    )
                    contact = await self._contacts.get_contact_for_run_for_update(
                        contact_id, request.contact_discovery_run_id
                    )
                    if run is None or contact is None:
                        raise EngagementOwnershipError(
                            "Selected contact no longer belongs to the requested Contact Discovery Run"
                        )
                    draft = await self._contacts.create_draft(
                        contact_id,
                        OutreachDraftCreate(
                            message_type=request.message_type,
                            channel=request.channel,
                            subject=item.subject,
                            body=item.body,
                        ),
                    )
                    draft_projection = _draft_projection(draft, request)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - persistence errors are summarized safely
                failure = _failure(contact_id, "persistence_error")
                results.append(failure)
                failures.append(
                    OutreachDraftFailure(
                        contact_id=contact_id,
                        error_category=failure.error_category or "persistence_error",
                        error=failure.error_message
                        or "The generated draft could not be saved.",
                    )
                )
                continue
            assert draft_projection is not None
            if request.message_type is OutreachMessageType.FOLLOW_UP:
                get_observability().event(
                    "engagement_outreach_follow_up_draft_generated",
                    engagement_contact_id=str(contact_id),
                    engagement_outreach_initial_draft_id=str(
                        selected_initial_ids[contact_id]
                    ),
                    engagement_outreach_draft_id=str(draft_projection.id),
                    engagement_outreach_channel=request.channel.value,
                )
            results.append(
                OutreachGenerationContactResult(
                    contact_id=contact_id, draft_id=draft_projection.id
                )
            )
            drafts.append(draft_projection)

        successful = sum(result.draft_id is not None for result in results)
        get_observability().event(
            "engagement_outreach_generation_completed",
            contact_discovery_run_id=str(request.contact_discovery_run_id),
            requested_count=len(request.contact_ids),
            successful_count=successful,
            failed_count=len(results) - successful,
            prompt_name=GENERATE_ENGAGEMENT_OUTREACH_DRAFT_PROMPT.name,
            prompt_version=GENERATE_ENGAGEMENT_OUTREACH_DRAFT_PROMPT.version,
            capability=LLMRole.ENGAGEMENT_OUTREACH_GENERATION.value,
        )
        return OutreachGenerationBatchResult(
            contact_discovery_run_id=request.contact_discovery_run_id,
            requested_count=len(request.contact_ids),
            successful_count=successful,
            failed_count=len(results) - successful,
            results=results,
            drafts=drafts,
            failures=failures,
        )


def _failure(
    contact_id: UUID,
    category: str,
    *,
    channel: OutreachChannel | None = None,
) -> OutreachGenerationContactResult:
    messages = {
        "timeout": "Draft generation timed out.",
        "invalid_output": "The generated draft did not meet the required format.",
        "provider_error": "Draft generation could not be completed.",
        "persistence_error": "The generated draft could not be saved.",
        "context_too_large": "The required context exceeds the configured size limit.",
    }
    if category == "missing_initial_draft":
        channel_name = "Email" if channel is OutreachChannel.EMAIL else "LinkedIn"
        message = f"A matching {channel_name} INITIAL draft must exist before a FOLLOW_UP can be generated."
    else:
        message = messages[category]
    return OutreachGenerationContactResult(
        contact_id=contact_id,
        error_category=category,
        error_message=message,
    )


def create_configured_engagement_outreach_generation_service(
    session: AsyncSession,
    settings: Settings | None = None,
) -> EngagementOutreachGenerationService:
    """Build Outreach Generation with the dedicated provider-neutral LLM role."""
    resolved_settings = settings if settings is not None else get_settings()
    provider = LLMRegistry(resolved_settings).for_role(
        LLMRole.ENGAGEMENT_OUTREACH_GENERATION
    )
    return EngagementOutreachGenerationService(
        session,
        InstrumentedLLMProvider(provider, capture_io=False, sanitize_errors=True),
        settings=resolved_settings,
    )
