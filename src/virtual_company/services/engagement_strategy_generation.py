"""Generate grounded Engagement Strategies and persist them for one Target."""

from __future__ import annotations

import asyncio
from time import perf_counter
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.config import Settings, get_settings
from virtual_company.db.models import EngagementStrategy, EngagementTarget
from virtual_company.domain.engagement.contracts import (
    MAX_ENGAGEMENT_STRATEGIES,
    MIN_ENGAGEMENT_STRATEGIES,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import StrategyInput, TargetRoleInput
from virtual_company.llm import (
    InstrumentedLLMProvider,
    LLMProvider,
    LLMRegistry,
    LLMRole,
)
from virtual_company.observability import Observability, get_observability
from virtual_company.repositories.engagement_run import EngagementRunRepository
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)
from virtual_company.services.engagement import EngagementService
from virtual_company.workflows.engagement.prompts import (
    GENERATE_ENGAGEMENT_STRATEGIES_PROMPT,
    EngagementStrategyPromptInput,
    generate_engagement_strategies_system_prompt,
    generate_engagement_strategies_user_prompt,
)

ENGAGEMENT_STRATEGY_GENERATION_TIMEOUT_SECONDS = 60


class GeneratedEngagementStrategy(BaseModel):
    """One unpersisted Strategy returned by structured generation."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value_proposition: str
    outreach_angle: str
    target_roles: list[TargetRoleInput] = Field(default_factory=list, strict=True)
    reasoning: str | None = None
    hypothesis_refs: list[str] = Field(strict=True, min_length=1)


class EngagementStrategyGenerationOutput(BaseModel):
    """Structured Strategy collection; fewer than the maximum is valid."""

    model_config = ConfigDict(extra="forbid")

    strategies: list[GeneratedEngagementStrategy] = Field(strict=True)


class EngagementStrategyGenerationValidationError(EngagementValidationError):
    """Raised when structured Strategy output violates the generation contract."""


def _build_strategy_prompt_input(
    target: EngagementTarget,
    hypothesis_refs: dict[str, UUID],
    max_strategies: int,
) -> EngagementStrategyPromptInput:
    """Project loaded persistence context into descriptive prompt input."""
    engagement = target.engagement_run.engagement
    exploration = engagement.exploration
    company = target.exploration_company.company
    hypotheses_by_id = {
        hypothesis_id: ref for ref, hypothesis_id in hypothesis_refs.items()
    }
    hypotheses = []
    for association in sorted(
        target.hypothesis_associations,
        key=lambda item: str(item.exploration_hypothesis_id),
    ):
        hypothesis = association.exploration_hypothesis
        facts = []
        for fact in sorted(hypothesis.facts, key=lambda item: str(item.id)):
            evidence = [
                {
                    "claim": item.claim,
                    "supporting_excerpt": item.supporting_excerpt,
                    "source_title": item.source_title,
                    "source_url": item.source_url,
                }
                for item in sorted(fact.evidence, key=lambda item: str(item.id))
            ]
            facts.append({"statement": fact.statement, "evidence": evidence})
        hypotheses.append(
            {
                "ref": hypotheses_by_id[hypothesis.id],
                "statement": hypothesis.statement,
                "supporting_facts": facts,
            }
        )

    return {
        "engagement_campaign": {
            "name": engagement.name,
            "description": engagement.description,
        },
        "exploration": {
            "name": exploration.name,
            "business_context": exploration.business_context,
        },
        "company": {
            "name": company.name,
            "website": company.website,
            "domain": company.domain,
            "industry": company.industry,
            "country": company.country,
            "state": company.state,
            "city": company.city,
            "employee_number": company.employee_number,
        },
        "selected_hypotheses": hypotheses,
        "max_strategies": max_strategies,
    }


class EngagementStrategyGenerationService:
    """Generate and persist Strategies without workflow orchestration."""

    def __init__(
        self,
        session: AsyncSession,
        provider: LLMProvider,
        *,
        settings: Settings | None = None,
        observability: Observability | None = None,
    ) -> None:
        self._session = session
        self._provider = provider
        self._settings = settings if settings is not None else get_settings()
        self._observability = observability or get_observability()
        self._runs = EngagementRunRepository(session)
        self._strategies = EngagementStrategyRepository(session)
        self._engagement = EngagementService(session, settings=self._settings)

    async def generate_for_target(
        self, target_id: UUID, *, execution_id: UUID | None = None
    ) -> list[EngagementStrategy]:
        """Generate at most the persisted Run limit and save all valid results."""
        async with self._session.begin():
            target = await self._runs.get_strategy_generation_target(target_id)
            if target is None:
                raise EngagementNotFoundError("Engagement target not found")

            run = target.engagement_run
            if not MIN_ENGAGEMENT_STRATEGIES <= run.max_strategies <= MAX_ENGAGEMENT_STRATEGIES:
                raise EngagementValidationError(
                    "Engagement Run max_strategies must be between 1 and 10"
                )
            hypotheses = sorted(
                target.hypothesis_associations,
                key=lambda item: str(item.exploration_hypothesis_id),
            )
            if not hypotheses:
                raise EngagementValidationError(
                    "Engagement Target must have selected hypotheses before Strategy generation"
                )

            existing = await self._strategies.list_by_target(target_id)
            if existing:
                raise EngagementConflictError(
                    "Strategies already exist for this target"
                )

            hypothesis_refs = {
                f"H{index}": association.exploration_hypothesis_id
                for index, association in enumerate(hypotheses, start=1)
            }
            max_strategies = run.max_strategies
            prompt_input = _build_strategy_prompt_input(
                target, hypothesis_refs, max_strategies
            )
            user_prompt = generate_engagement_strategies_user_prompt(prompt_input)
            run_id = run.id

        metadata: dict[str, str | int] = {
            "capability": LLMRole.ENGAGEMENT_STRATEGY_GENERATION.value,
            "provider": str(getattr(self._provider, "provider", "unknown")),
            "model": str(getattr(self._provider, "model", "unknown")),
            "prompt_name": GENERATE_ENGAGEMENT_STRATEGIES_PROMPT.name,
            "prompt_version": GENERATE_ENGAGEMENT_STRATEGIES_PROMPT.version,
            "engagement_run_id": str(run_id),
            "engagement_target_id": str(target_id),
            "selected_hypothesis_count": len(hypothesis_refs),
            "max_strategies": max_strategies,
        }
        self._observability.event("engagement_strategy_generation_started", **metadata)
        started = perf_counter()
        try:
            async with asyncio.timeout(ENGAGEMENT_STRATEGY_GENERATION_TIMEOUT_SECONDS):
                response = await self._provider.generate_structured(
                    system_prompt=generate_engagement_strategies_system_prompt(),
                    user_prompt=user_prompt,
                    response_model=EngagementStrategyGenerationOutput,
                )
            strategies = self._validate_response(
                response, hypothesis_refs, max_strategies
            )
            if not strategies:
                self._observability.event(
                    "engagement_strategy_generation_completed",
                    duration_ms=int((perf_counter() - started) * 1000),
                    generated_strategy_count=0,
                    **metadata,
                )
                return []
            if execution_id is None:
                persisted = await self._engagement.save_proposed_strategies(
                    target_id, strategies
                )
            else:
                persisted = await self._engagement.save_proposed_strategies(
                    target_id, strategies, execution_id=execution_id
                )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._observability.event(
                "engagement_strategy_generation_failed",
                duration_ms=int((perf_counter() - started) * 1000),
                error_type=type(error).__name__,
                **metadata,
            )
            raise

        self._observability.event(
            "engagement_strategy_generation_completed",
            duration_ms=int((perf_counter() - started) * 1000),
            generated_strategy_count=len(persisted),
            **metadata,
        )
        return persisted

    @staticmethod
    def _validate_response(
        response: Any,
        hypothesis_refs: dict[str, UUID],
        max_strategies: int,
    ) -> list[StrategyInput]:
        raw = response.model_dump() if isinstance(response, BaseModel) else response
        try:
            output = EngagementStrategyGenerationOutput.model_validate(raw)
        except ValidationError as error:
            raise EngagementStrategyGenerationValidationError(
                "Structured Engagement Strategy output is invalid"
            ) from error

        if len(output.strategies) > max_strategies:
            raise EngagementStrategyGenerationValidationError(
                "Generated Strategy count exceeds the Engagement Run limit"
            )

        validated: list[StrategyInput] = []
        for item in output.strategies:
            if len(item.hypothesis_refs) != len(set(item.hypothesis_refs)):
                raise EngagementStrategyGenerationValidationError(
                    "Generated Strategy contains duplicate hypothesis references"
                )
            if any(ref not in hypothesis_refs for ref in item.hypothesis_refs):
                raise EngagementStrategyGenerationValidationError(
                    "Generated Strategy references a Hypothesis not selected for its Target"
                )
            try:
                validated.append(
                    StrategyInput(
                        name=item.name,
                        value_proposition=item.value_proposition,
                        outreach_angle=item.outreach_angle,
                        target_roles=item.target_roles,
                        reasoning=item.reasoning,
                        hypothesis_ids=[
                            hypothesis_refs[ref] for ref in item.hypothesis_refs
                        ],
                    )
                )
            except ValidationError as error:
                raise EngagementStrategyGenerationValidationError(
                    "Generated Engagement Strategy content is invalid"
                ) from error
        return validated


def create_configured_engagement_strategy_generation_service(
    session: AsyncSession,
    settings: Settings | None = None,
) -> EngagementStrategyGenerationService:
    """Build Strategy generation with the configured Engagement LLM role."""
    resolved_settings = settings if settings is not None else get_settings()
    provider = LLMRegistry(resolved_settings).for_role(
        LLMRole.ENGAGEMENT_STRATEGY_GENERATION
    )
    return EngagementStrategyGenerationService(
        session,
        InstrumentedLLMProvider(
            provider,
            capture_io=False,
            sanitize_errors=True,
        ),
        settings=resolved_settings,
    )
