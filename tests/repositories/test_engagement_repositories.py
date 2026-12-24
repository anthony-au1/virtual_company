"""Persistence-operation tests for Engagement repositories."""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import (
    Engagement,
    EngagementContact,
    EngagementOutreachDraft,
    EngagementRun,
)
from virtual_company.domain.engagement.contracts import OutreachChannel
from virtual_company.domain.engagement.dtos import (
    EngagementCreate,
    StrategyInput,
)
from virtual_company.repositories.engagement import EngagementRepository
from virtual_company.repositories.engagement_contact import (
    EngagementContactRepository,
)
from virtual_company.repositories.engagement_run import EngagementRunRepository
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)


def test_engagement_run_orm_database_fallback_default_is_five() -> None:
    column = EngagementRun.__table__.c.max_strategies

    assert column.nullable is False
    assert column.default is not None
    assert column.default.arg == 5
    assert column.server_default is not None
    assert column.server_default.arg == "5"


def test_engagement_campaign_has_no_sealing_column() -> None:
    assert "sealed_at" not in Engagement.__table__.c


def test_initial_migration_database_fallback_default_is_five() -> None:
    migration_path = (
        Path(__file__).resolve().parents[1]
        / ".."
        / "alembic"
        / "versions"
        / "0001_initial_schema.py"
    ).resolve()
    migration = ast.parse(migration_path.read_text(encoding="utf-8"))

    def function_name(node: ast.expr) -> str | None:
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, ast.Name):
            return node.id
        return None

    create_table = next(
        node
        for node in ast.walk(migration)
        if isinstance(node, ast.Call)
        and function_name(node.func) == "create_table"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "engagement_run"
    )
    column = next(
        argument
        for argument in create_table.args[1:]
        if isinstance(argument, ast.Call)
        and function_name(argument.func) == "Column"
        and argument.args
        and isinstance(argument.args[0], ast.Constant)
        and argument.args[0].value == "max_strategies"
    )
    column_options = {keyword.arg: keyword.value for keyword in column.keywords}

    assert isinstance(column_options["server_default"], ast.Constant)
    assert column_options["server_default"].value == "5"
    assert isinstance(column_options["nullable"], ast.Constant)
    assert column_options["nullable"].value is False


@pytest.mark.asyncio
async def test_engagement_repository_create_flushes_without_reloading_model() -> None:
    session = MagicMock(spec=AsyncSession)
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    data = EngagementCreate(
        name="Example",
        description="Description",
        exploration_id=uuid4(),
    )

    created = await EngagementRepository(session).create(data)

    assert created.name == "Example"
    assert created.exploration_id == data.exploration_id
    session.add.assert_called_once_with(created)
    session.flush.assert_awaited_once()
    session.refresh.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_repository_observation_query_joins_source_exploration() -> None:
    observation_id = uuid4()
    exploration_id = uuid4()
    session = MagicMock(spec=AsyncSession)
    session.scalar = AsyncMock(return_value=exploration_id)

    result = await EngagementRunRepository(session).exploration_id_for_observation(
        observation_id
    )

    assert result == exploration_id
    sql = str(
        session.scalar.await_args.args[0].compile(dialect=postgresql.dialect())
    )
    assert "JOIN exploration_company" in sql
    assert "FROM exploration_run" in sql
    assert "exploration_company.id" in sql


@pytest.mark.asyncio
async def test_target_hypothesis_repository_operation_persists_association_rows() -> None:
    session = MagicMock(spec=AsyncSession)
    session.add_all = MagicMock()
    session.flush = AsyncMock()
    target_id = uuid4()
    hypothesis_ids = [uuid4(), uuid4()]

    await EngagementRunRepository(session).create_target_hypotheses(
        target_id, hypothesis_ids
    )

    associations = session.add_all.call_args.args[0]
    assert [item.engagement_target_id for item in associations] == [target_id] * 2
    assert [item.exploration_hypothesis_id for item in associations] == hypothesis_ids
    session.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_strategy_repository_creates_proposed_strategy_and_provenance() -> None:
    session = MagicMock(spec=AsyncSession)
    session.add = MagicMock()
    session.flush = AsyncMock()
    target_id = uuid4()
    hypothesis_id = uuid4()

    created = await EngagementStrategyRepository(session).create_proposed(
        target_id,
        [
            StrategyInput(
                name="Strategy",
                value_proposition="A supported benefit",
                outreach_angle="A relevant approach",
                target_roles=[
                    {"role": "CTO", "priority": 1, "reason": "Technical owner"}
                ],
                hypothesis_ids=[hypothesis_id],
            )
        ],
    )

    assert len(created) == 1
    assert created[0].status == "PROPOSED"
    assert created[0].engagement_target_id == target_id
    assert created[0].target_roles == [
        {"role": "CTO", "priority": 1, "reason": "Technical owner"}
    ]
    assert (
        created[0].hypothesis_associations[0].exploration_hypothesis_id
        == hypothesis_id
    )
    session.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_strategy_selection_repository_updates_only_proposed_rows() -> None:
    session = MagicMock(spec=AsyncSession)
    session.flush = AsyncMock()
    session.scalars = AsyncMock(return_value=[])
    target_id = uuid4()
    approved_id = uuid4()

    await EngagementStrategyRepository(session).finalize_selection(
        target_id, {approved_id}
    )

    sql = str(session.scalars.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "UPDATE engagement_strategy" in sql
    assert "engagement_strategy.status =" in sql
    assert "engagement_strategy.engagement_target_id =" in sql
    assert "RETURNING" in sql
    session.scalars.assert_awaited_once()
    session.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_deletion_eligibility_queries_compile_exists_subqueries() -> None:
    session = MagicMock(spec=AsyncSession)
    session.scalar = AsyncMock(return_value=False)
    run_id = uuid4()

    await EngagementContactRepository(session).has_drafts_for_discovery_run(run_id)
    draft_query = str(
        session.scalar.await_args.args[0].compile(dialect=postgresql.dialect())
    )
    assert "EXISTS (SELECT 1" in draft_query
    assert "FROM engagement_outreach_draft" in draft_query
    assert "JOIN engagement_contact" in draft_query

    await EngagementRunRepository(session).has_contact_discovery_runs(run_id)
    discovery_query = str(
        session.scalar.await_args.args[0].compile(dialect=postgresql.dialect())
    )
    assert "EXISTS (SELECT 1" in discovery_query
    assert "FROM engagement_contact_discovery_run" in discovery_query
    assert "JOIN engagement_strategy" in discovery_query
    assert "JOIN engagement_target" in discovery_query


@pytest.mark.asyncio
async def test_contact_reads_order_by_rank_with_stable_unranked_fallback() -> None:
    session = MagicMock(spec=AsyncSession)
    session.scalars = AsyncMock(return_value=[])
    run_id = uuid4()

    await EngagementContactRepository(session).list_contacts(run_id)

    compiled = session.scalars.await_args.args[0].compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "engagement_contact.rank ASC NULLS LAST" in sql
    assert "engagement_contact.created_at ASC" in sql
    assert "engagement_contact.id ASC" in sql
    assert EngagementContact.__table__.c.rank.nullable is True


@pytest.mark.asyncio
async def test_latest_initial_draft_query_is_bulk_scoped_and_deterministic() -> None:
    session = MagicMock(spec=AsyncSession)
    session.scalars = AsyncMock(return_value=[])
    run_id = uuid4()
    contact_ids = [uuid4(), uuid4()]

    result = await EngagementContactRepository(
        session
    ).get_latest_initial_drafts_for_contacts(
        run_id, contact_ids, OutreachChannel.LINKEDIN
    )

    compiled = session.scalars.await_args.args[0].compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert result == []
    assert "DISTINCT ON (engagement_outreach_draft.engagement_contact_id)" in sql
    assert "JOIN engagement_contact" in sql
    assert "engagement_contact.discovery_run_id =" in sql
    assert "engagement_contact.id IN" in sql
    assert "engagement_outreach_draft.message_type =" in sql
    assert "engagement_outreach_draft.channel =" in sql
    assert "engagement_outreach_draft.created_at DESC" in sql
    assert "engagement_outreach_draft.id DESC" in sql
    assert "engagement_outreach_draft.engagement_contact_id," in sql
    order_by = sql.partition(" ORDER BY ")[2]
    assert "engagement_outreach_draft.updated_at" not in order_by
    assert run_id in compiled.params.values()
    assert contact_ids in compiled.params.values()
    assert "INITIAL" in compiled.params.values()
    assert "LINKEDIN" in compiled.params.values()
    assert EngagementOutreachDraft.__table__.c.engagement_contact_id is not None


def test_contact_rank_orm_constraints_match_initial_schema_contract() -> None:
    constraints = {constraint.name: constraint for constraint in EngagementContact.__table__.constraints}
    assert "ck_engagement_contact_rank_positive" in constraints
    assert "uq_engagement_contact_run_rank" in constraints
