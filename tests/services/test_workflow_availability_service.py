"""Cross-workflow availability application rules."""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.repositories.workflow_availability import WorkflowEligibility
from virtual_company.services.workflow_availability import (
    WorkflowAvailability,
    WorkflowAvailabilityService,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("eligible_research", "eligible_exploration", "expected"),
    [
        (False, False, WorkflowAvailability(True, False, False)),
        (True, False, WorkflowAvailability(True, True, False)),
        (False, True, WorkflowAvailability(True, False, True)),
        (True, True, WorkflowAvailability(True, True, True)),
    ],
)
async def test_availability_maps_repository_eligibility(
    eligible_research: bool,
    eligible_exploration: bool,
    expected: WorkflowAvailability,
) -> None:
    eligibility = WorkflowEligibility(eligible_research, eligible_exploration)
    with patch(
        "virtual_company.services.workflow_availability.WorkflowAvailabilityRepository"
    ) as repository_type:
        repository_type.return_value.get_eligibility = AsyncMock(
            return_value=eligibility
        )
        service = WorkflowAvailabilityService(AsyncMock(spec=AsyncSession))

        assert await service.get_availability() == expected

        repository_type.return_value.get_eligibility.assert_awaited_once_with()
