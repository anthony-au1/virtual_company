"""Bounded cross-workflow eligibility query contract."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.repositories.workflow_availability import (
    WorkflowAvailabilityRepository,
    WorkflowEligibility,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("eligible_research", "eligible_exploration"),
    [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ],
)
async def test_get_returns_eligibility_from_one_bounded_query(
    eligible_research: bool,
    eligible_exploration: bool,
) -> None:
    session = MagicMock(spec=AsyncSession)
    result = MagicMock()
    result.one.return_value = (eligible_research, eligible_exploration)
    session.execute = AsyncMock(return_value=result)

    assert await WorkflowAvailabilityRepository(session).get_eligibility() == (
        WorkflowEligibility(
            has_eligible_research=eligible_research,
            has_eligible_exploration=eligible_exploration,
        )
    )

    session.execute.assert_awaited_once()
    compiled = session.execute.await_args.args[0].compile(
        dialect=postgresql.dialect()
    )
    sql = str(compiled).lower()
    assert sql.count("exists (") == 2
    assert "research_run.status = %(status_1)s" in sql
    assert "research_company_qualification.status = %(status_2)s" in sql
    assert "exploration_run.status = %(status_3)s" in sql
    assert list(compiled.params.values()).count("COMPLETED") == 2
    assert "QUALIFIED" in compiled.params.values()
    assert "count(" not in sql
