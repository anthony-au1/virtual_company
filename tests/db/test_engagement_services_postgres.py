"""PostgreSQL integration coverage for Engagement Phase 2 services."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from virtual_company.config import Settings
from virtual_company.db.models import (
    Campaign,
    Engagement,
    EngagementContactDiscoveryRun,
    EngagementRun,
    EngagementStrategy,
    EngagementStrategyHypothesis,
    EngagementTarget,
    EngagementTargetHypothesis,
    Exploration,
    ExplorationCompany,
    ExplorationFact,
    ExplorationHypothesis,
    ExplorationRun,
    ResearchCompany,
    ResearchRun,
    WorkflowExecution,
)
from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
)
from virtual_company.domain.engagement.dtos import (
    ContactCreate,
    ContactDiscoveryRunCreate,
    EngagementCreate,
    EngagementRunCreate,
    EngagementUpdate,
    OutreachDraftCreate,
    OutreachDraftUpdate,
    StrategyInput,
)
from virtual_company.services.engagement import EngagementService
from virtual_company.services.engagement_contact import EngagementContactService
from virtual_company.services.engagement_strategy_generation import (
    EngagementStrategyGenerationOutput,
    EngagementStrategyGenerationService,
)
from virtual_company.services.exploration import (
    ExplorationLifecycleConflictError,
    ExplorationService,
)
from virtual_company.services.obligation_generator import ObligationGenerator

PROJECT_ROOT = Path(__file__).resolve().parents[2]


async def create_observations(
    session: AsyncSession,
) -> tuple[tuple[UUID, UUID], tuple[UUID, UUID]]:
    async with session.begin():
        research_run = ResearchRun(
            campaign=Campaign(
                name="Engagement source test",
                target_count=1,
                max_companies_to_research=1,
                keywords=[],
            ),
            status="COMPLETED",
            companies_found=0,
        )
        observations = tuple(
            ExplorationCompany(
                run=ExplorationRun(
                    exploration=Exploration(name=name, business_context="Context"),
                    research_run=research_run,
                    status="COMPLETED",
                ),
                company=ResearchCompany(name=name),
            )
            for name in ("Original", "Replacement")
        )
        session.add_all(observations)
        await session.flush()
        original, replacement = observations
        return (
            (original.run.exploration_id, original.id),
            (replacement.run.exploration_id, replacement.id),
        )


@pytest.fixture(scope="module")
def migrated_database_url() -> str:
    database_url = os.getenv("ENGAGEMENT_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("ENGAGEMENT_TEST_DATABASE_URL is not configured")
    if not database_url.startswith("postgresql+asyncpg://"):
        pytest.fail("ENGAGEMENT_TEST_DATABASE_URL must use postgresql+asyncpg")

    async def existing_tables() -> list[str]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(
                    lambda sync_connection: inspect(sync_connection).get_table_names()
                )
        finally:
            await engine.dispose()

    tables = asyncio.run(existing_tables())
    if tables:
        pytest.fail(
            "ENGAGEMENT_TEST_DATABASE_URL must point to a fresh empty disposable "
            f"database; found tables: {', '.join(tables)}"
        )

    migration_env = os.environ.copy()
    migration_env["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=PROJECT_ROOT,
        env=migration_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        safe_stderr = result.stderr.replace(database_url, "<ENGAGEMENT_TEST_DATABASE_URL>")
        pytest.fail(f"Fresh-database Alembic upgrade failed:\n{safe_stderr}")
    return database_url


@pytest.mark.asyncio
async def test_engagement_services_validate_provenance_and_control_deletion(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    async with engine.connect() as connection:
        outer_transaction = await connection.begin()
        async with AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as session:
            campaign = Campaign(
                name="Engagement service test",
                target_count=1,
                max_companies_to_research=1,
                keywords=[],
            )
            research_run = ResearchRun(
                campaign=campaign,
                status="COMPLETED",
                companies_found=0,
            )
            explorations = [
                Exploration(name="Source A", business_context="Context A"),
                Exploration(name="Source B", business_context="Context B"),
            ]
            source_runs = [
                ExplorationRun(
                    exploration=exploration,
                    research_run=research_run,
                    status="COMPLETED",
                )
                for exploration in explorations
            ]
            companies = [
                ResearchCompany(name="Company A"),
                ResearchCompany(name="Company B"),
            ]
            observations = [
                ExplorationCompany(run=source_run, company=company)
                for source_run, company in zip(source_runs, companies, strict=True)
            ]
            hypotheses = [
                ExplorationHypothesis(
                    exploration_company=observation,
                    statement=f"Supported hypothesis {index}",
                )
                for index, observation in enumerate(observations)
            ]
            async with session.begin():
                session.add_all(
                    [
                        campaign,
                        research_run,
                        *explorations,
                        *source_runs,
                        *companies,
                        *observations,
                        *hypotheses,
                    ]
                )
                await session.flush()
                exploration_ids = [item.id for item in explorations]
                observation_ids = [item.id for item in observations]
                hypothesis_ids = [item.id for item in hypotheses]

            engagement_service = EngagementService(
                session, settings=Settings(engagement_max_strategies=5)
            )
            engagement = await engagement_service.create(
                EngagementCreate(
                    name="Example engagement",
                    exploration_id=explorations[0].id,
                )
            )
            engagement_id = engagement.id
            assert engagement.created_at is not None
            assert engagement.created_at.utcoffset() is not None
            async with session.begin():
                with pytest.raises(IntegrityError):
                    async with session.begin_nested():
                        session.add(
                            Engagement(
                                name="Invalid foreign key",
                                exploration_id=uuid4(),
                            )
                        )
                        await session.flush()

                async with session.begin_nested():
                    session.add_all(
                        [
                            WorkflowExecution(
                                workflow_type=workflow_type,
                                run_id=uuid4(),
                                status="QUEUED",
                            )
                    for workflow_type in (
                        "research",
                        "exploration",
                        "engagement_strategy",
                    )
                        ]
                    )
                    await session.flush()
                with pytest.raises(IntegrityError):
                    async with session.begin_nested():
                        session.add(
                            WorkflowExecution(
                                workflow_type="unsupported",
                                run_id=uuid4(),
                                status="QUEUED",
                            )
                        )
                        await session.flush()

            async with session.begin():
                assert await engagement_service.get_by_id(engagement_id) is not None
                assert await engagement_service.list_by_exploration_id(
                    exploration_ids[0]
                )
            with pytest.raises(EngagementNotFoundError, match="observation not found"):
                await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=engagement_id,
                        targets=[{"exploration_company_id": uuid4()}],
                    )
                )
            async with session.begin():
                assert await engagement_service.list_runs(engagement_id) == []
            started = await engagement_service.create_run(
                EngagementRunCreate(
                    engagement_id=engagement_id,
                    targets=[{
                        "exploration_company_id": observation_ids[0],
                        "hypothesis_ids": [hypothesis_ids[0]],
                    }],
                )
            )
            assert started.run.status == "QUEUED"
            assert started.run.max_strategies == 5
            assert [target.exploration_company_id for target in started.targets] == [
                observation_ids[0]
            ]
            run_id = started.run.id
            target_id = started.targets[0].id
            assert started.run.created_at is not None
            assert started.run.created_at.utcoffset() is not None
            async with session.begin():
                with pytest.raises(IntegrityError):
                    async with session.begin_nested():
                        session.add(
                            EngagementTargetHypothesis(
                                engagement_target_id=target_id,
                                exploration_hypothesis_id=hypothesis_ids[0],
                            )
                        )
                        await session.flush()

            before_run_count: int
            before_target_count: int
            before_target_row_count: int
            async with session.begin():
                before_run_count = await session.scalar(
                    select(func.count())
                    .select_from(EngagementRun)
                    .where(EngagementRun.engagement_id == engagement_id)
                )
                before_target_count = await session.scalar(
                    select(func.count())
                    .select_from(EngagementTargetHypothesis)
                    .join(
                        EngagementTarget,
                        EngagementTarget.id
                        == EngagementTargetHypothesis.engagement_target_id,
                    )
                    .join(EngagementRun)
                    .where(EngagementRun.engagement_id == engagement_id)
                )
                before_target_row_count = await session.scalar(
                    select(func.count())
                    .select_from(EngagementTarget)
                    .join(EngagementRun)
                    .where(EngagementRun.engagement_id == engagement_id)
                )
            rollback_service = EngagementService(session)

            async def fail_after_target_creation(
                target_id: UUID, hypothesis_ids: list[UUID]
            ) -> None:
                raise RuntimeError("Simulated association persistence failure")

            rollback_service._runs.create_target_hypotheses = fail_after_target_creation
            with pytest.raises(RuntimeError, match="Simulated association"):
                await rollback_service.create_run(
                    EngagementRunCreate(
                        engagement_id=engagement_id,
                        targets=[{
                            "exploration_company_id": observation_ids[0],
                            "hypothesis_ids": [hypothesis_ids[0]],
                        }],
                    )
                )
            async with session.begin():
                after_run_count = await session.scalar(
                    select(func.count())
                    .select_from(EngagementRun)
                    .where(EngagementRun.engagement_id == engagement_id)
                )
                after_target_count = await session.scalar(
                    select(func.count())
                    .select_from(EngagementTargetHypothesis)
                    .join(
                        EngagementTarget,
                        EngagementTarget.id
                        == EngagementTargetHypothesis.engagement_target_id,
                    )
                    .join(EngagementRun)
                    .where(EngagementRun.engagement_id == engagement_id)
                )
                after_target_row_count = await session.scalar(
                    select(func.count())
                    .select_from(EngagementTarget)
                    .join(EngagementRun)
                    .where(EngagementRun.engagement_id == engagement_id)
                )
            assert after_run_count == before_run_count
            assert after_target_count == before_target_count
            assert after_target_row_count == before_target_row_count
            async with session.begin():
                assert await engagement_service.get_run(engagement_id, run_id)
                targets = await engagement_service.list_targets(
                    engagement_id, run_id
                )
                assert targets is not None and len(targets) == 1
                execution = WorkflowExecution(
                    workflow_type="engagement_strategy", run_id=run_id, status="QUEUED"
                )
                session.add(execution)
                await session.flush()
                execution_id = execution.id
            with pytest.raises(EngagementConflictError, match="execution is active"):
                await engagement_service.delete_run(engagement_id, run_id)
            async with session.begin():
                execution = await session.get(WorkflowExecution, execution_id)
                assert execution is not None
                execution.status = "COMPLETED"
            async with session.begin():
                assert not await engagement_service._runs.has_active_execution(run_id)
                session.add(
                    WorkflowExecution(
                        workflow_type="engagement_contact_discovery",
                        run_id=run_id,
                        status="RUNNING",
                    )
                )
                await session.flush()
                assert not await engagement_service._runs.has_active_execution(run_id)
                await session.execute(
                    WorkflowExecution.__table__.update()
                    .where(WorkflowExecution.run_id == run_id)
                    .values(status="RUNNING")
                )
                assert await engagement_service._runs.has_active_execution(run_id)
                await session.execute(
                    WorkflowExecution.__table__.update()
                    .where(WorkflowExecution.workflow_type == "engagement_strategy")
                    .values(status="CANCELLED")
                )
                assert not await engagement_service._runs.has_active_execution(run_id)
            explicit_runs = [
                await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=engagement_id,
                        targets=[{"exploration_company_id": observation_ids[0]}],
                        max_strategies=value,
                    )
                )
                for value in (1, 10)
            ]
            assert [item.run.max_strategies for item in explicit_runs] == [1, 10]
            explicit_run_ids = [item.run.id for item in explicit_runs]

            with pytest.raises(EngagementOwnershipError):
                await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=engagement_id,
                        targets=[{"exploration_company_id": observation_ids[1]}],
                    )
                )

            with pytest.raises(EngagementOwnershipError):
                await engagement_service.save_proposed_strategies(
                    target_id,
                    [
                        StrategyInput(
                            name="Invalid provenance",
                            value_proposition="Benefit",
                            outreach_angle="Angle",
                            hypothesis_ids=[hypothesis_ids[1]],
                        )
                    ],
                )

            strategies = await engagement_service.save_proposed_strategies(
                target_id,
                [
                    StrategyInput(
                        name="Proposed A",
                        value_proposition="Supported benefit",
                        outreach_angle="Evidence-led approach",
                        target_roles=[
                            {
                                "role": "CTO",
                                "priority": 1,
                                "reason": "Owns technical integrations",
                            }
                        ],
                        hypothesis_ids=[hypothesis_ids[0]],
                    ),
                    StrategyInput(
                        name="Proposed B",
                        value_proposition="Another supported benefit",
                        outreach_angle="Another evidence-led approach",
                    ),
                ],
            )
            strategy_ids = [strategy.id for strategy in strategies]
            assert strategies[0].target_roles == [
                {
                    "role": "CTO",
                    "priority": 1,
                    "reason": "Owns technical integrations",
                }
            ]
            async with session.begin():
                await session.refresh(strategies[0])
                run = await session.get(EngagementRun, run_id)
                assert run is not None
                run.status = "COMPLETED"
                await session.flush()
            finalized = await engagement_service.finalize_strategy_selection(
                target_id, [strategy_ids[0]]
            )
            assert {item.id: item.status for item in finalized} == {
                strategy_ids[0]: "APPROVED",
                strategy_ids[1]: "DISCARDED",
            }
            async with session.begin():
                assert await engagement_service.list_strategies(
                    engagement_id, run_id, target_id
                )

            updated_engagement = await engagement_service.update(
                engagement_id, EngagementUpdate(name="Renamed engagement")
            )
            assert updated_engagement is not None
            assert updated_engagement.name == "Renamed engagement"
            with pytest.raises(EngagementConflictError):
                await engagement_service.update(
                    engagement_id,
                    EngagementUpdate(exploration_id=exploration_ids[1]),
                )

            contact_service = EngagementContactService(session)
            discovery = await contact_service.create_discovery_run(
                ContactDiscoveryRunCreate(
                    engagement_strategy_id=strategy_ids[0],
                )
            )
            discovery_id = discovery.id
            assert discovery.status == "QUEUED"
            assert discovery.engagement_strategy_id == strategy_ids[0]
            assert discovery.started_at is None
            assert discovery.completed_at is None
            repeat_discovery = await contact_service.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=strategy_ids[0])
            )
            repeat_discovery_id = repeat_discovery.id
            assert repeat_discovery_id != discovery_id
            (repeat_contact,) = await contact_service.create_contacts(
                repeat_discovery_id,
                [ContactCreate(full_name="Example Contact", verification_status="UNVERIFIED")],
            )
            assert repeat_contact.created_at.utcoffset() is not None
            async with session.begin():
                assert await contact_service.get_discovery_run(discovery_id)
                assert await contact_service.list_discovery_runs(strategy_ids[0])
            contact = await contact_service.create_contact(
                discovery_id,
                ContactCreate(
                    full_name="Example Contact",
                    verification_status="UNVERIFIED",
                    source_urls=[
                        {
                            "url": "https://example.test/profile",
                            "description": "Profile page",
                        }
                    ],
                ),
            )
            contact_id = contact.id
            assert contact.source_urls == [
                {
                    "url": "https://example.test/profile",
                    "description": "Profile page",
                }
            ]
            assert contact.created_at is not None
            assert contact.created_at.utcoffset() is not None
            draft = await contact_service.create_draft(
                discovery_id,
                contact_id,
                OutreachDraftCreate(
                    message_type="INITIAL",
                    channel="EMAIL",
                    subject="A relevant introduction",
                    body="A personalized message body.",
                ),
            )
            draft_id = draft.id
            with pytest.raises(EngagementOwnershipError):
                await contact_service.create_draft(
                    repeat_discovery_id,
                    contact_id,
                    OutreachDraftCreate(message_type="INITIAL", channel="EMAIL", body="Cross-run"),
                )
            async with session.begin():
                assert await contact_service.get_contact(discovery_id, contact_id)
                assert await contact_service.list_contacts(discovery_id)
                assert await contact_service.get_draft(
                    discovery_id, contact_id, draft_id
                )
                assert await contact_service.list_drafts(discovery_id, contact_id)
            updated_draft = await contact_service.update_draft(
                discovery_id,
                contact_id,
                draft_id,
                OutreachDraftUpdate(body="Edited message body."),
            )
            assert updated_draft is not None
            assert updated_draft.body == "Edited message body."

            with pytest.raises(EngagementConflictError):
                await contact_service.delete_contact(discovery_id, contact_id)
            with pytest.raises(EngagementConflictError):
                await contact_service.delete_discovery_run(discovery_id)
            with pytest.raises(EngagementConflictError, match="Contact Discovery history"):
                await engagement_service.delete_run(engagement_id, run_id)
            with pytest.raises(EngagementConflictError):
                await engagement_service.delete(engagement_id)

            assert await contact_service.delete_draft(
                discovery_id, contact_id, draft_id
            )
            assert await contact_service.delete_contact(discovery_id, contact_id)
            assert await contact_service.delete_discovery_run(discovery_id)
            assert await contact_service.delete_discovery_run(repeat_discovery_id)
            for explicit_run_id in explicit_run_ids:
                assert await engagement_service.delete_run(
                    engagement_id, explicit_run_id
                )
            with pytest.raises(EngagementConflictError, match="Strategies exist"):
                await engagement_service.delete_run(engagement_id, run_id)
            with pytest.raises(EngagementConflictError, match="Runs exist"):
                await engagement_service.delete(engagement_id)

        await outer_transaction.rollback()
    await engine.dispose()


@pytest.mark.asyncio
async def test_run_deletion_preserves_strategies_and_cleans_empty_target_hypotheses(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with engine.connect() as connection:
            outer_transaction = await connection.begin()
            async with AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                (exploration_id, observation_id), _ = await create_observations(session)
                async with session.begin():
                    hypothesis = ExplorationHypothesis(
                        exploration_company_id=observation_id,
                        statement="A supported opportunity",
                    )
                    session.add(hypothesis)
                    await session.flush()
                service = EngagementService(session)
                campaign = await service.create(
                    EngagementCreate(name="Deletion guard", exploration_id=exploration_id)
                )
                campaign_id = campaign.id
                hypothesis_id = hypothesis.id
                run_with_strategy = await service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[{
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }],
                    )
                )
                target_id = run_with_strategy.targets[0].id
                run_id = run_with_strategy.run.id
                strategies = await service.save_proposed_strategies(
                    target_id,
                    [
                        StrategyInput(
                            name=f"Proposal {index}",
                            value_proposition="A relevant benefit",
                            outreach_angle="A supported angle",
                                hypothesis_ids=[hypothesis_id] if index == 0 else [],
                        )
                        for index in range(2)
                    ],
                )
                strategy_ids = [item.id for item in strategies]

                with pytest.raises(EngagementConflictError, match="Strategies exist"):
                    await service.delete_run(campaign_id, run_id)

                async with session.begin():
                    assert await session.get(EngagementRun, run_id)
                    assert await session.get(EngagementTarget, target_id)
                    assert await session.scalar(
                        select(func.count()).select_from(EngagementStrategyHypothesis).where(
                            EngagementStrategyHypothesis.engagement_strategy_id == strategy_ids[0]
                        )
                    ) == 1
                    assert await session.scalar(
                        select(func.count()).select_from(EngagementStrategy).where(
                            EngagementStrategy.id.in_(strategy_ids)
                        )
                    ) == 2

                empty_run = await service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[{
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }],
                    )
                )
                empty_target_id = empty_run.targets[0].id
                assert await service.delete_run(campaign_id, empty_run.run.id)
                async with session.begin():
                    assert await session.get(EngagementRun, empty_run.run.id) is None
                    assert await session.get(EngagementTarget, empty_target_id) is None
                    assert await session.scalar(
                        select(func.count()).select_from(EngagementTargetHypothesis).where(
                            EngagementTargetHypothesis.engagement_target_id == empty_target_id
                        )
                    ) == 0

            await outer_transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_strategy_management_and_zero_contact_history_guard_postgres(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            async with session.begin():
                hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="A supported partnership opportunity",
                )
                session.add(hypothesis)
                await session.flush()
            service = EngagementService(session)
            campaign = await service.create(
                EngagementCreate(
                    name="Strategy management", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            hypothesis_id = hypothesis.id
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[{
                        "exploration_company_id": observation_id,
                        "hypothesis_ids": [hypothesis_id],
                    }],
                )
            )
            target_id, run_id = started.targets[0].id, started.run.id
            strategies = await service.save_proposed_strategies(
                target_id,
                [
                    StrategyInput(
                        name=f"Strategy {index}",
                        value_proposition="A supported benefit",
                        outreach_angle="A relevant approach",
                            hypothesis_ids=[hypothesis_id],
                    )
                    for index in range(2)
                ],
            )
            first, second = strategies
            first_id, second_id = first.id, second.id

            async with session.begin():
                listed = await service.list_strategies_for_run(campaign_id, run_id)
                assert listed is not None
                assert {item.id for item in listed} == {item.id for item in strategies}
                detail = await service.get_strategy(campaign_id, run_id, first_id)
                assert detail is not None
                assert detail.hypothesis_associations[0].exploration_hypothesis.id == hypothesis_id
                assert await service.get_strategy(campaign_id, run_id, uuid4()) is None

            approved = await service.approve_strategy(campaign_id, run_id, first_id)
            discarded = await service.discard_strategy(campaign_id, run_id, second_id)
            assert approved is not None and approved.status == "APPROVED"
            assert discarded is not None and discarded.status == "DISCARDED"
            with pytest.raises(EngagementConflictError):
                await service.approve_strategy(campaign_id, run_id, first_id)

            assert await service.delete_strategy(campaign_id, run_id, second_id)
            async with session.begin():
                assert await session.get(EngagementStrategy, second_id) is None
                assert await session.scalar(
                    select(func.count()).select_from(EngagementStrategyHypothesis).where(
                        EngagementStrategyHypothesis.engagement_strategy_id == second_id
                    )
                ) == 0
                assert await session.get(ExplorationHypothesis, hypothesis_id) is not None
                assert await session.get(EngagementTarget, target_id) is not None
                assert await session.get(EngagementRun, run_id) is not None

            contact_service = EngagementContactService(session)
            discovery = await contact_service.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=first_id)
            )
            discovery_id = discovery.id
            assert discovery.status == "QUEUED"
            async with session.begin():
                assert await contact_service.list_contacts(discovery_id) == []
            with pytest.raises(EngagementConflictError, match="Contact Discovery history"):
                await service.delete_strategy(campaign_id, run_id, first_id)
            with pytest.raises(EngagementConflictError, match="Contact Discovery history"):
                await service.delete_run(campaign_id, run_id)
            async with session.begin():
                assert await session.get(EngagementStrategy, first_id) is not None
                assert await session.get(EngagementTarget, target_id) is not None
                assert await session.get(EngagementRun, run_id) is not None
                assert await session.get(EngagementContactDiscoveryRun, discovery_id) is not None

            empty_run = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[{"exploration_company_id": observation_id}],
                )
            )
            (unblocked_strategy,) = await service.save_proposed_strategies(
                empty_run.targets[0].id,
                [StrategyInput(
                    name="Removable",
                    value_proposition="Benefit",
                    outreach_angle="Angle",
                )],
            )
            assert await service.delete_strategy(
                campaign_id, empty_run.run.id, unblocked_strategy.id
            )
            assert await service.delete_run(campaign_id, empty_run.run.id)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_strategy_delete_serializes_with_discovery_creation_postgres(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            service = EngagementService(session)
            campaign = await service.create(
                EngagementCreate(
                    name="Strategy deletion race", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[{"exploration_company_id": observation_id}],
                )
            )
            (strategy,) = await service.save_proposed_strategies(
                started.targets[0].id,
                [StrategyInput(
                    name="Concurrency", value_proposition="Benefit", outreach_angle="Angle"
                )],
            )
            run_id, strategy_id = started.run.id, strategy.id
            approved = await service.approve_strategy(campaign_id, run_id, strategy_id)
            assert approved is not None

        ready = asyncio.Event()

        async def create_discovery():
            async with AsyncSession(engine, expire_on_commit=False) as session:
                await ready.wait()
                return await EngagementContactService(session).create_discovery_run(
                    ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id)
                )

        async def delete_strategy():
            async with AsyncSession(engine, expire_on_commit=False) as session:
                await ready.wait()
                return await EngagementService(session).delete_strategy(
                    campaign_id, run_id, strategy_id
                )

        discovery_task = asyncio.create_task(create_discovery())
        delete_task = asyncio.create_task(delete_strategy())
        ready.set()
        discovery_result, deletion_result = await asyncio.gather(
            discovery_task, delete_task, return_exceptions=True
        )

        if deletion_result is True:
            assert isinstance(discovery_result, EngagementNotFoundError)
        else:
            assert isinstance(deletion_result, EngagementConflictError)
            assert not isinstance(discovery_result, BaseException)
        async with (
            AsyncSession(engine, expire_on_commit=False) as session,
            session.begin(),
        ):
            persisted_strategy = await session.get(EngagementStrategy, strategy_id)
            assert (persisted_strategy is None) == (deletion_result is True)
            if persisted_strategy is not None:
                assert await session.scalar(
                    select(func.count()).select_from(EngagementContactDiscoveryRun).where(
                        EngagementContactDiscoveryRun.engagement_strategy_id
                        == strategy_id
                    )
                ) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_strategy_generation_persists_proposed_strategy_and_selected_hypothesis_link(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ProviderStub:
        provider = "test-provider"
        model = "test-model"

        def __init__(self) -> None:
            self.calls = 0

        async def generate_structured(
            self, *, system_prompt: str, user_prompt: str, response_model: type
        ) -> object:
            self.calls += 1
            assert response_model.__name__ == "EngagementStrategyGenerationOutput"
            assert "The company announced an expanded platform." in user_prompt
            return EngagementStrategyGenerationOutput(
                strategies=[
                    {
                        "name": "Integration opportunity",
                        "value_proposition": "Connect the expanded platform more easily.",
                        "outreach_angle": "Discuss integration following the expansion.",
                        "target_roles": [],
                        "reasoning": "The selected hypothesis identifies a possible need.",
                        "hypothesis_refs": ["H1"],
                    }
                ]
            )

    engine = create_async_engine(migrated_database_url)
    try:
        async with engine.connect() as connection:
            outer_transaction = await connection.begin()
            async with AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                (exploration_id, observation_id), _ = await create_observations(session)
                async with session.begin():
                    fact = ExplorationFact(
                        exploration_company_id=observation_id,
                        statement="The company announced an expanded platform.",
                    )
                    hypothesis = ExplorationHypothesis(
                        exploration_company_id=observation_id,
                        statement="The expansion may create integration needs.",
                        facts=[fact],
                    )
                    session.add(hypothesis)
                    await session.flush()
                    hypothesis_id = hypothesis.id

                engagement_service = EngagementService(session)
                campaign = await engagement_service.create(
                    EngagementCreate(name="Generation test", exploration_id=exploration_id)
                )
                campaign_id = campaign.id
                started = await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[{
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }],
                        max_strategies=1,
                    )
                )
                run_id = started.run.id
                target_id = started.targets[0].id
                provider = ProviderStub()
                generation = EngagementStrategyGenerationService(session, provider)

                strategies = await generation.generate_for_target(target_id)

                assert len(strategies) == 1
                strategy_id = strategies[0].id
                assert strategies[0].engagement_target_id == target_id
                assert strategies[0].status == "PROPOSED"
                with pytest.raises(EngagementConflictError, match="already exist"):
                    await generation.generate_for_target(target_id)
                with pytest.raises(EngagementConflictError, match="already exist"):
                    await engagement_service.save_proposed_strategies(
                        target_id,
                        [
                            StrategyInput(
                                name="Attempted append",
                                value_proposition="Another benefit",
                                outreach_angle="Another angle",
                                hypothesis_ids=[hypothesis_id],
                            )
                        ],
                    )
                assert provider.calls == 1
                with pytest.raises(EngagementConflictError, match="Strategies exist"):
                    await engagement_service.delete_run(campaign_id, run_id)
                async with session.begin():
                    assert await session.scalar(
                        select(EngagementStrategyHypothesis.exploration_hypothesis_id).where(
                            EngagementStrategyHypothesis.engagement_strategy_id == strategy_id
                        )
                    ) == hypothesis_id
                    assert await session.scalar(
                        select(func.count()).select_from(EngagementStrategy).where(
                            EngagementStrategy.engagement_target_id == target_id
                        )
                    ) == 1
                    persisted_strategy = await session.get(EngagementStrategy, strategy_id)
                    assert persisted_strategy is not None
                    assert persisted_strategy.name == "Integration opportunity"
                    assert persisted_strategy.status == "PROPOSED"
                    assert await session.scalar(
                        select(func.count()).select_from(WorkflowExecution).where(
                            WorkflowExecution.run_id == run_id
                        )
                    ) == 0
                    run = await session.get(EngagementRun, run_id)
                    target = await session.get(EngagementTarget, target_id)
                    assert run is not None and run.status == "QUEUED"
                    assert target is not None and target.status == "QUEUED"

                second_run = await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[{
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }],
                        max_strategies=1,
                    )
                )
                failing_target_id = second_run.targets[0].id
                failing_generation = EngagementStrategyGenerationService(
                    session, ProviderStub()
                )
                create_proposed = failing_generation._engagement._strategies.create_proposed

                async def fail_after_insert(target_id, inputs):
                    await create_proposed(target_id, inputs)
                    raise RuntimeError("Injected Strategy persistence failure")

                monkeypatch.setattr(
                    failing_generation._engagement._strategies,
                    "create_proposed",
                    fail_after_insert,
                )
                with pytest.raises(RuntimeError, match="Injected Strategy persistence failure"):
                    await failing_generation.generate_for_target(failing_target_id)
                async with session.begin():
                    assert await session.scalar(
                        select(func.count()).select_from(EngagementStrategy).where(
                            EngagementStrategy.engagement_target_id == failing_target_id
                        )
                    ) == 0

            await outer_transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_strategy_generations_only_persist_once(
    migrated_database_url: str,
) -> None:
    class GateProvider:
        provider = "test-provider"
        model = "test-model"

        def __init__(self) -> None:
            self.calls = 0
            self.arrived = 0
            self.lock = asyncio.Lock()
            self.release = asyncio.Event()

        async def generate_structured(
            self, *, system_prompt: str, user_prompt: str, response_model: type
        ) -> object:
            self.calls += 1
            async with self.lock:
                self.arrived += 1
                if self.arrived == 2:
                    self.release.set()
            await self.release.wait()
            return EngagementStrategyGenerationOutput(
                strategies=[
                    {
                        "name": "Concurrent proposal",
                        "value_proposition": "Connect the expanded platform more easily.",
                        "outreach_angle": "Discuss integration following the expansion.",
                        "target_roles": [],
                        "reasoning": "The selected hypothesis identifies a possible need.",
                        "hypothesis_refs": ["H1"],
                    }
                ]
            )

    engine = create_async_engine(migrated_database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as setup:
            (exploration_id, observation_id), _ = await create_observations(setup)
            async with setup.begin():
                hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="The expansion may create integration needs.",
                )
                setup.add(hypothesis)
                await setup.flush()
                hypothesis_id = hypothesis.id
            engagement_service = EngagementService(setup)
            campaign = await engagement_service.create(
                EngagementCreate(name="Concurrent generation", exploration_id=exploration_id)
            )
            started = await engagement_service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign.id,
                    targets=[{
                        "exploration_company_id": observation_id,
                        "hypothesis_ids": [hypothesis_id],
                    }],
                    max_strategies=5,
                )
            )
            target_id = started.targets[0].id

        provider = GateProvider()
        async with (
            AsyncSession(engine, expire_on_commit=False) as first_session,
            AsyncSession(engine, expire_on_commit=False) as second_session,
        ):
            first = EngagementStrategyGenerationService(first_session, provider)
            second = EngagementStrategyGenerationService(second_session, provider)
            async with asyncio.timeout(10):
                outcomes = await asyncio.gather(
                    first.generate_for_target(target_id),
                    second.generate_for_target(target_id),
                    return_exceptions=True,
                )

        assert provider.calls == 2
        assert sum(isinstance(item, EngagementConflictError) for item in outcomes) == 1
        successful = [item for item in outcomes if isinstance(item, list)]
        assert len(successful) == 1 and len(successful[0]) == 1
        async with AsyncSession(engine) as verify, verify.begin():
            assert await verify.scalar(
                select(func.count()).select_from(EngagementStrategy).where(
                    EngagementStrategy.engagement_target_id == target_id
                )
            ) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_engagement_writes_use_current_state_across_sessions(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with (
            AsyncSession(engine, expire_on_commit=False) as first,
            AsyncSession(engine, expire_on_commit=False) as second,
            AsyncSession(engine, expire_on_commit=False) as third,
        ):
            (old_source_id, old_observation_id), (new_source_id, new_observation_id) = (
                await create_observations(first)
            )

            service = EngagementService(first)
            other = EngagementService(second)
            engagement = await service.create(
                EngagementCreate(name="Cross-session campaign", exploration_id=old_source_id)
            )
            engagement_id = engagement.id
            moved = await other.update(
                engagement_id, EngagementUpdate(exploration_id=new_source_id)
            )
            assert moved is not None and moved.exploration_id == new_source_id
            assert engagement.exploration_id == old_source_id
            with pytest.raises(EngagementOwnershipError):
                await service.create_run(
                    EngagementRunCreate(
                        engagement_id=engagement_id,
                        targets=[{"exploration_company_id": old_observation_id}],
                    )
                )
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=engagement_id,
                    targets=[{"exploration_company_id": new_observation_id}],
                )
            )
            target_id, run_id = started.targets[0].id, started.run.id
            proposal = StrategyInput(
                name="Proposal", value_proposition="Benefit", outreach_angle="Angle"
            )
            (strategy,) = await service.save_proposed_strategies(target_id, [proposal])
            strategy_id = strategy.id
            competing = EngagementService(third)
            async with third.begin():
                cached_strategies = await competing.list_strategies(
                    engagement_id, run_id, target_id
                )
            assert cached_strategies and cached_strategies[0].status == "PROPOSED"
            async with second.begin():
                run = await second.get(EngagementRun, run_id)
                assert run is not None
                run.status = "COMPLETED"
                cached_selection = await other.list_strategies(engagement_id, run_id, target_id)
                assert cached_selection and cached_selection[0].status == "PROPOSED"
            (approved,) = await service.finalize_strategy_selection(target_id, [strategy_id])
            assert approved.status == "APPROVED"
            with pytest.raises(EngagementConflictError, match="already exist"):
                await competing.save_proposed_strategies(target_id, [proposal])
            with pytest.raises(EngagementConflictError, match="already been finalized"):
                await other.finalize_strategy_selection(target_id, [])
            async with third.begin():
                persisted = await competing.list_strategies(engagement_id, run_id, target_id)
            assert persisted and [(item.id, item.status) for item in persisted] == [
                (strategy_id, "APPROVED")
            ]

            contacts = EngagementContactService(first)
            discovery = await contacts.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id)
            )
            contact = await contacts.create_contact(
                discovery.id, ContactCreate(full_name="Example", verification_status="UNVERIFIED")
            )
            draft = await contacts.create_draft(
                discovery.id,
                contact.id,
                OutreachDraftCreate(message_type="INITIAL", channel="EMAIL", body="Original"),
            )
            edited = await EngagementContactService(second).update_draft(
                discovery.id, contact.id, draft.id, OutreachDraftUpdate(body="Replacement")
            )
            assert edited is not None and edited.body == "Replacement"
            assert draft.body == "Original"
            restored = await contacts.update_draft(
                discovery.id, contact.id, draft.id, OutreachDraftUpdate(body="Original")
            )
            assert restored is not None and restored.body == "Original"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_campaign_reparenting_tracks_current_run_count(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENGAGEMENT_MAX_STRATEGIES", "7")
    configured = Settings()
    monkeypatch.delenv("ENGAGEMENT_MAX_STRATEGIES")
    defaults = Settings()
    engine = create_async_engine(migrated_database_url)
    try:
        async with (
            AsyncSession(engine, expire_on_commit=False) as first,
            AsyncSession(engine, expire_on_commit=False) as second,
            AsyncSession(engine) as observer,
        ):
            (source_a, _), (source_b, observation_id) = await create_observations(first)
            service = EngagementService(first, settings=configured)
            other = EngagementService(second, settings=defaults)
            campaign = await service.create(EngagementCreate(name="Reparent", exploration_id=source_a))
            campaign_id = campaign.id
            assert not hasattr(campaign, "sealed_at")
            assert "sealed_at" not in Engagement.__table__.c
            moved = await other.update(campaign_id, EngagementUpdate(exploration_id=source_b))
            assert moved and moved.exploration_id == source_b
            run_data = EngagementRunCreate(
                engagement_id=campaign_id,
                targets=[{"exploration_company_id": observation_id}],
            )

            async def fail_after_insert(target_id: UUID, hypothesis_ids: list[UUID]) -> None:
                raise RuntimeError("Injected first Run failure")

            with monkeypatch.context() as patches:
                patches.setattr(service._runs, "create_target_hypotheses", fail_after_insert)
                with pytest.raises(RuntimeError, match="Injected first Run failure"):
                    await service.create_run(run_data)
            async with observer.begin():
                assert await EngagementService(observer).list_runs(campaign_id) == []

            ready, release = asyncio.Event(), asyncio.Event()
            update_pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()
            create_links = service._runs.create_target_hypotheses
            lock_campaign = other._engagements.get_by_id_for_update

            async def pause_run(target_id: UUID, hypothesis_ids: list[UUID]) -> None:
                await create_links(target_id, hypothesis_ids)
                ready.set()
                await release.wait()

            async def capture_lock(engagement_id: UUID) -> Engagement | None:
                update_pid.set_result(await second.scalar(select(func.pg_backend_pid())))
                return await lock_campaign(engagement_id)

            async def expect_conflict() -> None:
                with pytest.raises(EngagementConflictError, match="Runs exist"):
                    await other.update(campaign_id, EngagementUpdate(exploration_id=source_a))

            with monkeypatch.context() as patches:
                patches.setattr(service._runs, "create_target_hypotheses", pause_run)
                patches.setattr(other._engagements, "get_by_id_for_update", capture_lock)
                async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
                    run_task = tasks.create_task(service.create_run(run_data))
                    await ready.wait()
                    tasks.create_task(expect_conflict())
                    pid = await update_pid
                    async with observer.begin():
                        while not await observer.scalar(select(func.pg_blocking_pids(pid))):
                            await asyncio.sleep(0.01)
                    release.set()
            first_run = run_task.result().run
            assert first_run.max_strategies == 7

            second_run = await service.create_run(run_data)
            with pytest.raises(EngagementConflictError, match="Runs exist"):
                await other.update(campaign_id, EngagementUpdate(exploration_id=source_a))
            noop = await other.update(campaign_id, EngagementUpdate(exploration_id=source_b, name="Renamed"))
            assert noop and noop.name == "Renamed"
            explicit = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[{"exploration_company_id": observation_id}],
                    max_strategies=3,
                )
            )
            assert explicit.run.max_strategies == 3
            default_run = await EngagementService(second, settings=defaults).create_run(run_data)
            assert default_run.run.max_strategies == 5
            for run_id in (first_run.id, second_run.run.id, explicit.run.id, default_run.run.id):
                assert await service.delete_run(campaign_id, run_id)
                if run_id == first_run.id:
                    with pytest.raises(EngagementConflictError, match="Runs exist"):
                        await other.update(campaign_id, EngagementUpdate(exploration_id=source_a))
            reparented = await other.update(campaign_id, EngagementUpdate(exploration_id=source_a, description="Updated"))
            assert reparented and reparented.exploration_id == source_a
            assert reparented.description == "Updated"
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_exploration_deletion_conflicts_with_engagement_without_runs(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            async with session.begin():
                exploration = Exploration(name="Pre-run source", business_context="Context")
                session.add(exploration)
                await session.flush()
                exploration_id = exploration.id
            engagements = EngagementService(session)
            engagement = await engagements.create(
                EngagementCreate(name="References source", exploration_id=exploration_id)
            )
            engagement_id = engagement.id
            explorations = ExplorationService(session, MagicMock(spec=ObligationGenerator))
            with pytest.raises(ExplorationLifecycleConflictError, match="Engagement Campaigns"):
                await explorations.delete(exploration_id)
            assert await engagements.delete(engagement_id)
            assert await explorations.delete(exploration_id)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_fresh_migration_has_no_engagement_seal_and_database_default_of_five(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    expected_tables = {
        "engagement",
        "engagement_run",
        "engagement_target",
        "engagement_target_hypothesis",
        "engagement_strategy",
        "engagement_strategy_hypothesis",
        "engagement_contact_discovery_run",
        "engagement_contact",
        "engagement_outreach_draft",
    }
    async with engine.connect() as connection:
        table_names = await connection.run_sync(
            lambda sync_connection: set(inspect(sync_connection).get_table_names())
        )
        assert expected_tables <= table_names
        campaign_columns = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).get_columns("engagement")
        )
        assert "sealed_at" not in {column["name"] for column in campaign_columns}

        columns = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).get_columns(
                "engagement_run"
            )
        )
        max_strategies = next(
            column for column in columns if column["name"] == "max_strategies"
        )
        assert max_strategies["nullable"] is False
        assert max_strategies["default"] == "5"
        check_constraints = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).get_check_constraints(
                "engagement_run"
            )
        )
        assert check_constraints == []
    await engine.dispose()
