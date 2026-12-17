"""Application service for Exploration definitions and their Obligations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import (
    Exploration,
    ExplorationEvidence,
    ExplorationFact,
    ExplorationHypothesis,
    ExplorationObligation,
    ExplorationRun,
)
from virtual_company.domain.exploration.contracts import ExplorationEligibilityError
from virtual_company.domain.exploration.run import ExplorationRunStatus
from virtual_company.repositories.dtos import (
    ExplorationCreate,
    ExplorationRunCreate,
    ExplorationUpdate,
)
from virtual_company.repositories.exploration import ExplorationRepository
from virtual_company.repositories.exploration_company import (
    ExplorationCompanyRepository,
)
from virtual_company.repositories.exploration_evidence import (
    ExplorationEvidenceRepository,
)
from virtual_company.repositories.exploration_fact import ExplorationFactRepository
from virtual_company.repositories.exploration_hypothesis import (
    ExplorationHypothesisRepository,
)
from virtual_company.repositories.exploration_obligation import (
    ExplorationObligationRepository,
)
from virtual_company.repositories.exploration_run import (
    ExplorationRunClaimOutcome,
    ExplorationRunClaimResult,
    ExplorationRunRepository,
)
from virtual_company.repositories.research_company_qualification import (
    ResearchCompanyQualificationRepository,
)
from virtual_company.repositories.research_run import ResearchRunRepository
from virtual_company.repositories.workflow_availability import (
    WorkflowAvailabilityRepository,
)
from virtual_company.repositories.workflow_execution import WorkflowExecutionRepository
from virtual_company.services.obligation_generator import (
    ObligationGenerationResult,
    ObligationGenerator,
    create_configured_obligation_generator,
)


class ExplorationLifecycleConflictError(ValueError):
    """Raised when a lifecycle rule prevents changing an Exploration."""


# Preserve the existing service error name for callers while sharing the same
# lifecycle conflict type with DELETE.
ExplorationGenerationConflictError = ExplorationLifecycleConflictError


class ExplorationObligationGenerationError(RuntimeError):
    """Raised when obligation generation fails for technical reasons."""


class ExplorationStartNotFoundError(LookupError):
    """Raised when a source ResearchRun does not exist."""


class ExplorationStartConflictError(ValueError):
    """Raised when a source ResearchRun is not finalized."""


class ExplorationCompanySelectionError(ValueError):
    """Raised when one or more selected companies are outside the result set."""


@dataclass(frozen=True)
class StartedExplorationRun:
    run: ExplorationRun
    company_ids: list[UUID]


@dataclass(frozen=True)
class ExplorationRunSummary:
    id: UUID
    exploration_id: UUID
    research_run_id: UUID
    status: ExplorationRunStatus
    created_at: datetime
    started_at: datetime
    completed_at: datetime | None
    campaign_name: str
    selected_company_count: int


@dataclass(frozen=True)
class ExplorationRunPage:
    items: list[ExplorationRunSummary]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class ExplorationRunCompanySummary:
    id: UUID
    company_id: UUID
    name: str
    website: str | None
    domain: str | None
    selectable_hypothesis_count: int


@dataclass(frozen=True)
class ExplorationRunCompanyPage:
    items: list[ExplorationRunCompanySummary]
    total: int
    limit: int
    offset: int


class ExplorationService:
    """Coordinate application behavior for Explorations and Obligations."""

    def __init__(
        self,
        session: AsyncSession,
        generator: ObligationGenerator | None = None,
    ) -> None:
        self._session = session
        self._explorations = ExplorationRepository(session)
        self._obligations = ExplorationObligationRepository(session)
        self._runs = ExplorationRunRepository(session)
        self._run_companies = ExplorationCompanyRepository(session)
        self._evidence = ExplorationEvidenceRepository(session)
        self._facts = ExplorationFactRepository(session)
        self._hypotheses = ExplorationHypothesisRepository(session)
        self._research_runs = ResearchRunRepository(session)
        self._qualifications = ResearchCompanyQualificationRepository(session)
        self._workflow_availability = WorkflowAvailabilityRepository(session)
        self._generator = generator or create_configured_obligation_generator()

    async def create(
        self, name: str, business_context: str, max_obligations: int = 10
    ) -> Exploration:
        if not await self._workflow_availability.has_eligible_research():
            # The eligibility SELECT autobegins a read transaction. Close it
            # before rejecting or invoking the external obligation provider.
            await self._session.rollback()
            raise ExplorationEligibilityError(
                "A completed Research Run with a qualified company is required"
            )
        # Provider work must not run while a database transaction is open.
        await self._session.rollback()
        result = await self._generate(business_context, max_obligations)
        async with self._session.begin():
            exploration = await self._explorations.create(
                ExplorationCreate(
                    name=name,
                    business_context=business_context,
                    max_obligations=max_obligations,
                )
            )
            await self._obligations.create_many(
                exploration.id,
                [item.description for item in result.obligations],
            )
            return exploration

    async def get_by_id(self, exploration_id: UUID) -> Exploration | None:
        return await self._explorations.get_by_id(exploration_id)

    async def list(
        self, limit: int = 50, offset: int = 0, eligible_for_engagement: bool = False
    ) -> tuple[list[Exploration], int]:
        return await self._explorations.list(limit, offset, eligible_for_engagement)

    async def update(
        self, exploration_id: UUID, data: ExplorationUpdate
    ) -> Exploration | None:
        async with self._session.begin():
            current = await self._explorations.get_by_id_for_update(exploration_id)
            if current is None:
                return None

            name = data.name if "name" in data.model_fields_set else current.name
            business_context = (
                data.business_context
                if "business_context" in data.model_fields_set
                else current.business_context
            )
            max_obligations = (
                data.max_obligations
                if "max_obligations" in data.model_fields_set
                else current.max_obligations
            )
            generation_inputs_changed = (
                business_context != current.business_context
                or max_obligations != current.max_obligations
            )
            any_fields_changed = name != current.name or generation_inputs_changed

            if not any_fields_changed:
                return await self._explorations.update(exploration_id, data)

            if await self._runs.exists_for_exploration(exploration_id):
                raise ExplorationLifecycleConflictError(
                    "Exploration name, business context, and maximum obligations "
                    "cannot change after the Exploration has been run"
                )

            if not generation_inputs_changed:
                return await self._explorations.update(
                    exploration_id, ExplorationUpdate(name=name)
                )

            result = await self._generate(business_context, max_obligations)
            updated = await self._explorations.update(
                exploration_id,
                ExplorationUpdate(
                    name=name,
                    business_context=business_context,
                    max_obligations=max_obligations,
                ),
            )
            await self._obligations.replace_for_exploration(
                exploration_id,
                [item.description for item in result.obligations],
            )
            return updated

    async def delete(self, exploration_id: UUID) -> bool:
        """Delete a pre-run Exploration and its generated obligations atomically."""
        async with self._session.begin():
            exploration = await self._explorations.get_by_id_for_update(exploration_id)
            if exploration is None:
                return False
            if await self._runs.exists_for_exploration(exploration_id):
                raise ExplorationLifecycleConflictError(
                    "This Exploration cannot be deleted because it has already been run."
                )
            if await self._explorations.has_engagements(exploration_id):
                raise ExplorationLifecycleConflictError(
                    "This Exploration cannot be deleted while Engagement Campaigns exist."
                )
            await self._obligations.delete_for_exploration_id(exploration_id)
            await self._explorations.delete(exploration)
            return True

    async def start_run(
        self, exploration_id: UUID, research_run_id: UUID, company_ids: list[UUID]
    ) -> StartedExplorationRun | None:
        """Create a run and its selected-company snapshot under the parent lock."""
        unique_company_ids = list(dict.fromkeys(company_ids))
        async with self._session.begin():
            exploration = await self._explorations.get_by_id_for_update(exploration_id)
            if exploration is None:
                return None

            research_run = await self._research_runs.get_by_id(research_run_id)
            if research_run is None:
                raise ExplorationStartNotFoundError("Research run not found")
            if research_run.status != "COMPLETED":
                raise ExplorationStartConflictError(
                    "Only completed ResearchRuns can start an ExplorationRun"
                )

            eligible_ids = await self._qualifications.list_member_company_ids(
                research_run_id, unique_company_ids
            )
            if eligible_ids != set(unique_company_ids):
                raise ExplorationCompanySelectionError(
                    "One or more selected companies are not in this ResearchRun"
                )

            run = await self._runs.create(
                ExplorationRunCreate(
                    exploration_id=exploration_id,
                    research_run_id=research_run_id,
                    status=ExplorationRunStatus.READY.value,
                )
            )
            await self._run_companies.create_many(run.id, unique_company_ids)
            return StartedExplorationRun(run=run, company_ids=unique_company_ids)

    async def list_runs(
        self,
        exploration_id: UUID,
        limit: int = 50,
        offset: int = 0,
        *,
        eligible_for_engagement: bool = False,
    ) -> ExplorationRunPage | None:
        """List one paginated Run summary page for an existing Exploration."""
        if await self._explorations.get_by_id(exploration_id) is None:
            return None
        if eligible_for_engagement:
            rows, total = await self._runs.list_eligible_page(
                exploration_id, limit, offset
            )
        else:
            rows, total = await self._runs.list_with_summary(
                exploration_id, limit, offset
            )
        return ExplorationRunPage(
            items=[
                ExplorationRunSummary(
                    id=run.id,
                    exploration_id=run.exploration_id,
                    research_run_id=run.research_run_id,
                    status=ExplorationRunStatus(run.status),
                    created_at=run.created_at,
                    started_at=run.started_at,
                    completed_at=run.completed_at,
                    campaign_name=campaign_name,
                    selected_company_count=count,
                )
                for run, campaign_name, count in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def claim_run_for_execution(
        self, exploration_id: UUID, run_id: UUID
    ) -> ExplorationRunClaimResult | None:
        """Claim an owned READY run in a transaction committed before return."""
        async with self._session.begin():
            if await self._explorations.get_by_id(exploration_id) is None:
                return None
            run = await self._runs.get_by_id(run_id)
            if run is None or run.exploration_id != exploration_id:
                return None
            result = await self._runs.claim_for_execution(run_id)
            if result.outcome is ExplorationRunClaimOutcome.CLAIMED:
                await WorkflowExecutionRepository(self._session).create_queued(
                    "exploration", run_id
                )
        return result

    async def fail_queued_execution(self, run_id: UUID) -> bool:
        """Guardedly fail an Exploration enqueue rejected before Redis accepted it."""
        async with self._session.begin():
            return await WorkflowExecutionRepository(self._session).fail_queued(
                "exploration", run_id
            )

    async def get_run(
        self, exploration_id: UUID, run_id: UUID
    ) -> ExplorationRun | None:
        run = await self._runs.get_by_id(run_id)
        if run is None or run.exploration_id != exploration_id:
            return None
        return run

    async def get_run_status_summary(
        self, exploration_id: UUID, run_id: UUID
    ) -> tuple[ExplorationRun, str, int] | None:
        return await self._runs.get_status_summary(exploration_id, run_id)

    async def list_run_companies(
        self,
        exploration_id: UUID,
        run_id: UUID,
        *,
        eligible_for_engagement: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> ExplorationRunCompanyPage | None:
        if await self.get_run(exploration_id, run_id) is None:
            return None
        rows, total = await self._run_companies.list_page_by_run(
            exploration_id,
            run_id,
            limit,
            offset,
            eligible_for_engagement=eligible_for_engagement,
        )
        return ExplorationRunCompanyPage(
            items=[
                ExplorationRunCompanySummary(
                    id=link.id,
                    company_id=company.id,
                    name=company.name,
                    website=company.website,
                    domain=company.domain,
                    selectable_hypothesis_count=count,
                )
                for link, company, count in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def list_company_evidence(
        self, exploration_id: UUID, company_link_id: UUID
    ) -> list[ExplorationEvidence] | None:
        company = await self._run_companies.get_for_exploration(
            company_link_id, exploration_id
        )
        if company is None:
            return None
        return await self._evidence.list_by_exploration_company_id(company_link_id)

    async def list_company_facts(
        self, exploration_id: UUID, company_link_id: UUID
    ) -> list[ExplorationFact] | None:
        company = await self._run_companies.get_for_exploration(
            company_link_id, exploration_id
        )
        if company is None:
            return None
        return await self._facts.list_by_exploration_company_id(company_link_id)

    async def list_company_hypotheses(
        self, exploration_id: UUID, company_link_id: UUID
    ) -> list[ExplorationHypothesis] | None:
        company = await self._run_companies.get_for_exploration(
            company_link_id, exploration_id
        )
        if company is None:
            return None
        return await self._hypotheses.list_by_exploration_company_id(company_link_id)

    async def list_obligations(
        self, exploration_id: UUID
    ) -> list[ExplorationObligation] | None:
        if await self._explorations.get_by_id(exploration_id) is None:
            return None
        return await self._obligations.list_by_exploration_id(exploration_id)

    async def _generate(
        self, business_context: str, max_obligations: int
    ) -> ObligationGenerationResult:
        try:
            return await self._generator.generate(business_context, max_obligations)
        except Exception as error:
            raise ExplorationObligationGenerationError(
                "Obligation generation failed"
            ) from error
