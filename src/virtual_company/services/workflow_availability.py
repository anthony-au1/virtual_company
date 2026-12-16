"""Application service for cross-workflow creation availability."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.repositories.workflow_availability import (
    WorkflowAvailabilityRepository,
)


@dataclass(frozen=True)
class WorkflowAvailability:
    """Workflow entry-point availability derived from persisted eligibility."""

    research: bool
    exploration: bool
    engagement: bool


class WorkflowAvailabilityService:
    """Determine which workflow entry points have eligible source records."""

    def __init__(self, session: AsyncSession) -> None:
        self._repository = WorkflowAvailabilityRepository(session)

    async def get_availability(self) -> WorkflowAvailability:
        eligibility = await self._repository.get_eligibility()
        return WorkflowAvailability(
            research=True,
            exploration=eligibility.has_eligible_research,
            engagement=eligibility.has_eligible_exploration,
        )
