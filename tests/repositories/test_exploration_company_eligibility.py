"""Database query contracts for Engagement eligible Exploration companies."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.repositories.exploration_company import (
    ExplorationCompanyRepository,
)


@pytest.mark.asyncio
async def test_eligible_company_page_is_scoped_counted_and_bounded():
    session = MagicMock(spec=AsyncSession)
    session.scalar = AsyncMock(return_value=2)
    session.execute = AsyncMock(return_value=SimpleNamespace(all=list))

    rows, total = await ExplorationCompanyRepository(session).list_page_by_run(
        uuid4(), uuid4(), limit=10, offset=20, eligible_for_engagement=True,
    )

    assert rows == []
    assert total == 2
    statement = session.execute.await_args.args[0]
    sql = str(statement.compile(dialect=postgresql.dialect())).lower()
    assert "exploration_run.exploration_id" in sql
    assert "exploration_run.status =" in sql
    assert "exists" in sql
    assert "group by exploration_hypothesis.exploration_company_id" in sql
    assert "order by exploration_company.id asc" in sql
    assert "limit" in sql and "offset" in sql
