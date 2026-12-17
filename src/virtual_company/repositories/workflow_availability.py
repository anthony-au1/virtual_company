"""Bounded existence checks for workflow creation eligibility."""

from dataclasses import dataclass

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import (
    ExplorationCompany,
    ExplorationHypothesis,
    ExplorationRun,
    ResearchCompanyQualification,
    ResearchRun,
)
from virtual_company.domain.exploration.run import ExplorationRunStatus
from virtual_company.domain.research.qualification import (
    ResearchCompanyQualificationStatus,
)
from virtual_company.domain.research.run import ResearchRunStatus


@dataclass(frozen=True)
class WorkflowEligibility:
    """Persisted eligibility facts used to determine workflow availability."""

    has_eligible_research: bool
    has_eligible_exploration: bool


class WorkflowAvailabilityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_eligibility(self) -> WorkflowEligibility:
        """Evaluate both eligibility facts with EXISTS predicates in one query."""
        eligible_research = self._eligible_research_predicate()
        eligible_exploration = exists(
            select(ExplorationHypothesis.id)
            .join(
                ExplorationCompany,
                ExplorationCompany.id == ExplorationHypothesis.exploration_company_id,
            )
            .join(ExplorationRun, ExplorationRun.id == ExplorationCompany.exploration_run_id)
            .where(ExplorationRun.status == ExplorationRunStatus.COMPLETED.value)
        )
        research, exploration = (
            await self._session.execute(
                select(eligible_research, eligible_exploration)
            )
        ).one()
        return WorkflowEligibility(
            has_eligible_research=bool(research),
            has_eligible_exploration=bool(exploration),
        )

    async def has_eligible_research(self) -> bool:
        """Check for a completed Research Run with a qualified company."""
        return bool(
            await self._session.scalar(
                select(self._eligible_research_predicate())
            )
        )

    @staticmethod
    def _eligible_research_predicate():
        return exists(
            select(ResearchCompanyQualification.id)
            .join(ResearchRun, ResearchRun.id == ResearchCompanyQualification.research_run_id)
            .where(
                ResearchRun.status == ResearchRunStatus.COMPLETED.value,
                ResearchCompanyQualification.status
                == ResearchCompanyQualificationStatus.QUALIFIED.value,
            )
        )
