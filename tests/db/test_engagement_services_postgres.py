"""PostgreSQL integration coverage for Engagement Phase 2 services."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from httpx import Response as HTTPResponse
from redis.exceptions import ResponseError
from sqlalchemy import event, func, inspect, select
from sqlalchemy.exc import IntegrityError, InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from taskiq import SendTaskError

from virtual_company.api.dependencies import (
    get_engagement_service,
    get_exploration_service,
    get_session,
)
from virtual_company.config import Settings
from virtual_company.db.models import (
    Campaign,
    Engagement,
    EngagementContact,
    EngagementContactDiscoveryRun,
    EngagementOutreachDraft,
    EngagementRun,
    EngagementStrategy,
    EngagementStrategyHypothesis,
    EngagementTarget,
    EngagementTargetHypothesis,
    Exploration,
    ExplorationCompany,
    ExplorationFact,
    ExplorationHypothesis,
    ExplorationObligation,
    ExplorationRun,
    ResearchCompany,
    ResearchCompanyQualification,
    ResearchRun,
    WorkflowExecution,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    ContactCreate,
    ContactDiscoveryRunCreate,
    EngagementCreate,
    EngagementRunCreate,
    EngagementRunTargetCreate,
    EngagementUpdate,
    OutreachDraftCreate,
    OutreachDraftUpdate,
    OutreachGenerationRequest,
    StrategyInput,
)
from virtual_company.main import app
from virtual_company.repositories.engagement_contact import EngagementContactRepository
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)
from virtual_company.repositories.exploration_company import (
    ExplorationCompanyRepository,
)
from virtual_company.repositories.exploration_run import ExplorationRunRepository
from virtual_company.repositories.workflow_execution import (
    ExecutionOwnershipLostError,
    WorkflowExecutionClaimOutcome,
    WorkflowExecutionRepository,
)
from virtual_company.services.engagement import EngagementService
from virtual_company.services.engagement_contact import EngagementContactService
from virtual_company.services.engagement_contact_discovery import (
    EngagementContactDiscoveryService,
)
from virtual_company.services.engagement_outreach_generation import (
    EngagementOutreachGenerationService,
)
from virtual_company.services.engagement_strategy_generation import (
    EngagementStrategyGenerationService,
)
from virtual_company.services.exploration import (
    ExplorationLifecycleConflictError,
    ExplorationService,
)
from virtual_company.services.obligation_generator import (
    ObligationGenerator,
)
from virtual_company.task_queue.lifecycle import (
    claim_workflow_run,
    heartbeat_workflow_run,
    transition_workflow_run,
)
from virtual_company.task_queue.reconciliation import reconcile_taskiq_runs_once
from virtual_company.task_queue.tasks import execute_workflow
from virtual_company.task_queue.workflow_types import WorkflowType
from virtual_company.tools.web_fetch import WebPage
from virtual_company.tools.web_search import SearchResponse, SearchResult
from virtual_company.workflows.engagement import graph as engagement_graph
from virtual_company.workflows.engagement.schemas import (
    EngagementStrategyGenerationOutput,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEST_HYPOTHESIS_IDS: dict[UUID, UUID] = {}


async def persist_test_draft(
    session: AsyncSession, contact_id: UUID, data: OutreachDraftCreate
) -> EngagementOutreachDraft:
    """Persist a Draft through the repository for test setup."""
    async with session.begin():
        return await EngagementContactRepository(session).create_draft(contact_id, data)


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
        original_hypothesis = ExplorationHypothesis(
            exploration_company=original, statement="Original hypothesis"
        )
        replacement_hypothesis = ExplorationHypothesis(
            exploration_company=replacement, statement="Replacement hypothesis"
        )
        session.add_all([original_hypothesis, replacement_hypothesis])
        await session.flush()
        TEST_HYPOTHESIS_IDS[original.id] = original_hypothesis.id
        TEST_HYPOTHESIS_IDS[replacement.id] = replacement_hypothesis.id
        return (
            (original.run.exploration_id, original.id),
            (replacement.run.exploration_id, replacement.id),
        )


async def hypothesis_for(session: AsyncSession, observation_id: UUID) -> UUID:
    del session  # Keep fixture lookup from autobeginning the caller's transaction.
    return TEST_HYPOTHESIS_IDS[observation_id]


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
        safe_stderr = result.stderr.replace(
            database_url, "<ENGAGEMENT_TEST_DATABASE_URL>"
        )
        pytest.fail(f"Fresh-database Alembic upgrade failed:\n{safe_stderr}")
    return database_url


@pytest.mark.asyncio
async def test_exploration_creation_eligibility_and_historical_reads_postgres(
    migrated_database_url: str,
) -> None:
    """Real routes enforce persisted eligibility before provider work."""
    engine = create_async_engine(migrated_database_url)
    provider_calls = 0
    try:
        async with engine.connect() as connection:
            outer_transaction = await connection.begin()
            async with AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                class Provider:
                    async def generate_structured(
                        self, *, system_prompt, user_prompt, response_model
                    ):
                        del system_prompt, user_prompt
                        nonlocal provider_calls
                        assert not session.in_transaction()
                        provider_calls += 1
                        return response_model.model_validate(
                            {"obligations": [{"description": "Assess market fit"}]}
                        )

                async def override_session():
                    yield session

                app.dependency_overrides[get_session] = override_session
                app.dependency_overrides[get_exploration_service] = lambda: ExplorationService(
                    session, ObligationGenerator(Provider())
                )
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    initial_exploration_count = await session.scalar(
                        select(func.count()).select_from(Exploration)
                    )

                    async def eligibility_status() -> bool:
                        response = await client.get("/api/v1/workflows/availability")
                        assert response.status_code == 200
                        return response.json()["exploration"]

                    async def create_campaign() -> HTTPResponse:
                        return await client.post(
                            "/api/v1/explorations",
                            json={
                                "name": "Eligibility test",
                                "business_context": "Assess a market opportunity",
                            },
                        )

                    async def create_research_source(
                        run_status: str, qualification_status: str
                    ) -> None:
                        campaign = Campaign(
                            name=f"Source {uuid4()}",
                            target_count=1,
                            max_companies_to_research=1,
                            keywords=[],
                        )
                        company = ResearchCompany(name=f"Company {uuid4()}")
                        run = ResearchRun(
                            campaign=campaign,
                            status=run_status,
                            companies_found=1,
                        )
                        session.add_all([campaign, company, run])
                        await session.flush()
                        session.add(
                            ResearchCompanyQualification(
                                research_run_id=run.id,
                                campaign_id=campaign.id,
                                company_id=company.id,
                                status=qualification_status,
                                criteria_results={},
                            )
                        )
                        await session.flush()
                        await session.commit()

                    assert await eligibility_status() is False
                    response = await create_campaign()
                    assert response.status_code == 422
                    assert provider_calls == 0
                    assert await session.scalar(
                        select(func.count()).select_from(Exploration)
                    ) == initial_exploration_count

                    history = Exploration(
                        name="Historical definition",
                        business_context="Existing historical context",
                    )
                    session.add(history)
                    await session.flush()
                    await session.commit()
                    historical = await client.get(
                        f"/api/v1/explorations/{history.id}"
                    )
                    assert historical.status_code == 200
                    assert historical.json()["id"] == str(history.id)
                    history_list = await client.get("/api/v1/explorations")
                    assert history_list.status_code == 200
                    assert history_list.json()["total"] == initial_exploration_count + 1

                    await create_research_source("RUNNING", "QUALIFIED")
                    assert await eligibility_status() is False
                    assert (await create_campaign()).status_code == 422
                    assert provider_calls == 0

                    await create_research_source("COMPLETED", "NOT_QUALIFIED")
                    assert await eligibility_status() is False
                    assert (await create_campaign()).status_code == 422
                    assert provider_calls == 0

                    await create_research_source("COMPLETED", "QUALIFIED")
                    assert await eligibility_status() is True
                    created = await create_campaign()
                    assert created.status_code == 201
                    assert provider_calls == 1
                    assert created.json()["name"] == "Eligibility test"
                    assert created.json()["business_context"] == "Assess a market opportunity"
                    assert await session.scalar(
                        select(func.count()).select_from(ExplorationObligation)
                    ) == 1
                    assert await session.scalar(
                        select(func.count()).select_from(Exploration)
                    ) == initial_exploration_count + 2
        if outer_transaction.is_active:
            await outer_transaction.rollback()
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_engagement_execution_preparation_commits_run_target_and_execution_together(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with (
            AsyncSession(engine, expire_on_commit=False) as session,
            AsyncSession(engine) as observer,
        ):
            (exploration_id, observation_id), _ = await create_observations(session)
            service = EngagementService(session)
            campaign = await service.create_campaign(
                EngagementCreate(
                    name="Execution preparation", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            data = EngagementRunCreate(
                engagement_id=campaign_id,
                targets=[
                    {
                        "exploration_company_id": observation_id,
                        "hypothesis_ids": [
                            await hypothesis_for(session, observation_id)
                        ],
                    }
                ],
            )
            create_queued = WorkflowExecutionRepository.create_queued
            rolled_back_run_id: UUID | None = None

            async def fail_registration(
                repository: WorkflowExecutionRepository,
                workflow_type: str,
                run_id: UUID,
            ) -> WorkflowExecution:
                nonlocal rolled_back_run_id
                await create_queued(repository, workflow_type, run_id)
                rolled_back_run_id = run_id
                async with observer.begin():
                    assert await observer.get(EngagementRun, run_id) is None
                raise RuntimeError("Injected registration failure")

            with monkeypatch.context() as patches:
                patches.setattr(
                    WorkflowExecutionRepository, "create_queued", fail_registration
                )
                with pytest.raises(RuntimeError, match="Injected registration failure"):
                    await service.prepare_queued_run(data)

            assert rolled_back_run_id is not None
            prepared = await service.prepare_queued_run(data)
            run_id, target_id = prepared.run.id, prepared.targets[0].id
            async with observer.begin():
                assert await observer.get(EngagementRun, rolled_back_run_id) is None
                assert (
                    await observer.scalar(
                        select(EngagementTarget.id).where(
                            EngagementTarget.engagement_run_id == rolled_back_run_id
                        )
                    )
                    is None
                )
                assert (
                    await observer.scalar(
                        select(WorkflowExecution.id).where(
                            WorkflowExecution.run_id == rolled_back_run_id
                        )
                    )
                    is None
                )
                run = await observer.get(EngagementRun, run_id)
                target = await observer.get(EngagementTarget, target_id)
                execution = await observer.scalar(
                    select(WorkflowExecution).where(WorkflowExecution.run_id == run_id)
                )
                assert run is not None and run.status == "QUEUED"
                assert target is not None and target.engagement_run_id == run_id
                assert (
                    execution is not None
                    and execution.workflow_type == "engagement_strategy"
                )
                assert execution.status == "QUEUED" and execution.queued_at is not None
                assert execution.started_at is None and execution.completed_at is None
                execution_id = execution.id

            with pytest.raises(IntegrityError):
                async with session.begin():
                    await create_queued(
                        WorkflowExecutionRepository(session),
                        "engagement_strategy",
                        run_id,
                    )
            with pytest.raises(EngagementConflictError, match="execution is active"):
                await service.delete_run(campaign_id, run_id)
            assert await service.fail_queued_execution(run_id)
            assert not await service.fail_queued_execution(run_id)
            async with observer.begin():
                run = await observer.get(EngagementRun, run_id)
                execution = await observer.get(WorkflowExecution, execution_id)
                target = await observer.get(EngagementTarget, target_id)
                assert run is not None and execution is not None
                assert target is not None
                assert run.status == execution.status == target.status == "FAILED"
                assert (
                    run.started_at is execution.started_at is target.started_at is None
                )
                assert run.completed_at == execution.completed_at == target.completed_at
                assert target.completed_at is not None
                assert run.error_message == "Execution could not be scheduled"
            assert await service.delete_run(campaign_id, run_id)
            async with observer.begin():
                assert await observer.get(WorkflowExecution, execution_id) is not None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_phase_8b1_eligible_source_and_historical_run_projection(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    query_count = [0]

    def count_query(*_args) -> None:
        query_count[0] += 1

    event.listen(engine.sync_engine, "before_cursor_execute", count_query)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            async with session.begin():
                extra_hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="Second selectable hypothesis",
                )
                session.add(extra_hypothesis)
                await session.flush()
                extra_hypothesis_id = extra_hypothesis.id
                empty_hypothesis_run = ExplorationRun(
                    exploration_id=exploration_id,
                    research_run=ResearchRun(
                        campaign=Campaign(
                            name="No hypotheses",
                            target_count=1,
                            max_companies_to_research=1,
                            keywords=[],
                        ),
                        status="COMPLETED",
                        companies_found=0,
                    ),
                    status="COMPLETED",
                )
                empty_hypothesis_run.companies.append(
                    ExplorationCompany(
                        company=ResearchCompany(name="No hypothesis company")
                    )
                )
                session.add(empty_hypothesis_run)
                ineligible_exploration = Exploration(
                    name="Completed source without selectable hypotheses",
                    business_context="Context",
                )
                session.add(
                    ExplorationRun(
                        exploration=ineligible_exploration,
                        research_run=ResearchRun(
                            campaign=Campaign(
                                name="No selectable hypotheses",
                                target_count=1,
                                max_companies_to_research=1,
                                keywords=[],
                            ),
                            status="COMPLETED",
                            companies_found=0,
                        ),
                        status="COMPLETED",
                        companies=[
                            ExplorationCompany(
                                company=ResearchCompany(name="No hypothesis")
                            )
                        ],
                    )
                )
                await session.flush()
                empty_run_id = empty_hypothesis_run.id
                ineligible_exploration_id = ineligible_exploration.id

            exploration_runs, run_total = await ExplorationRunRepository(
                session
            ).list_eligible_page(exploration_id, 1, 0)
            assert run_total == 1
            assert exploration_runs[0][0].status == "COMPLETED"
            assert exploration_runs[0][0].id != empty_run_id
            await session.commit()

            eligible_companies, company_total = await ExplorationCompanyRepository(
                session
            ).list_page_by_run(
                exploration_id,
                exploration_runs[0][0].id,
                1,
                0,
                eligible_for_engagement=True,
            )
            assert company_total == 1
            assert eligible_companies[0][2] == 2
            await session.commit()
            ineligible_companies, ineligible_total = await ExplorationCompanyRepository(
                session
            ).list_page_by_run(
                exploration_id,
                empty_run_id,
                10,
                0,
                eligible_for_engagement=True,
            )
            assert ineligible_companies == []
            assert ineligible_total == 0
            wrong_campaign, wrong_campaign_total = await ExplorationCompanyRepository(
                session
            ).list_page_by_run(
                uuid4(),
                exploration_runs[0][0].id,
                10,
                0,
                eligible_for_engagement=True,
            )
            assert wrong_campaign == []
            assert wrong_campaign_total == 0
            await session.commit()

            service = EngagementService(session)
            with pytest.raises(EngagementValidationError, match="not eligible"):
                await service.create_campaign(
                    EngagementCreate(
                        name="Rejected ineligible source",
                        exploration_id=ineligible_exploration_id,
                    )
                )
            campaign = await service.create_campaign(
                EngagementCreate(name="Persisted source", exploration_id=exploration_id)
            )
            created_runs = [
                await service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign.id,
                        targets=[
                            EngagementRunTargetCreate(
                                exploration_company_id=observation_id,
                                hypothesis_ids=[
                                    TEST_HYPOTHESIS_IDS[observation_id],
                                    extra_hypothesis_id,
                                ],
                            )
                        ],
                    )
                )
                for _ in range(3)
            ]
            created = created_runs[-1]
            target_id = created.targets[0].id
            await service.save_proposed_strategies(
                target_id,
                [
                    StrategyInput(
                        name=f"Strategy {index}",
                        value_proposition="value",
                        outreach_angle="angle",
                        hypothesis_ids=[TEST_HYPOTHESIS_IDS[observation_id]],
                    )
                    for index in (1, 2)
                ],
            )

            query_count[0] = 0
            async with AsyncSession(engine, expire_on_commit=False) as history_session:
                page = await EngagementService(history_session).list_run_summaries(
                    campaign.id, 100, 0
                )
            summary_query_count = query_count[0]
            query_count[0] = 0
            async with AsyncSession(engine, expire_on_commit=False) as single_session:
                await EngagementService(single_session).list_run_summaries(
                    campaign.id, 1, 0
                )
            single_item_summary_query_count = query_count[0]
            query_count[0] = 0
            assert page.total == 3
            summary = page.items[0]
            assert summary.id == created.run.id
            assert summary.selected_hypothesis_count == 2
            assert summary.generated_strategy_count == 2
            assert summary.target_companies[0].company_name == "Original"
            async with AsyncSession(engine, expire_on_commit=False) as detail_session:
                details = await EngagementService(detail_session).get_run_detail(
                    campaign.id, created.run.id
                )
            detail_query_count = query_count[0]
            assert summary_query_count == 9
            assert single_item_summary_query_count == summary_query_count
            assert details is not None
            assert detail_query_count == 10
            assert details.targets[0].exploration_company_id == observation_id
            assert len(details.targets[0].hypotheses) == 2
            assert details.selected_hypothesis_count == 2
            assert details.generated_strategy_count == 2
            assert details.exploration_id == exploration_id
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count_query)
        await engine.dispose()


@pytest.mark.asyncio
async def test_eligible_exploration_run_pagination_maps_campaign_and_company_counts(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    now = datetime.now(UTC)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
            exploration = Exploration(
                name="Paginated eligible exploration", business_context="Context"
            )
            session.add(exploration)
            await session.flush()
            run_ids: list[UUID] = []
            expected_counts = (3, 2, 1)
            for index, count in enumerate(expected_counts):
                research_run = ResearchRun(
                    campaign=Campaign(
                        name=f"Source campaign {index}",
                        target_count=1,
                        max_companies_to_research=1,
                        keywords=[],
                    ),
                    status="COMPLETED",
                    companies_found=count,
                )
                company_links = [
                    ExplorationCompany(
                        company=ResearchCompany(name=f"Company {index}-{n}")
                    )
                    for n in range(count)
                ]
                company_links[0].hypotheses = [
                    ExplorationHypothesis(
                        statement=f"Selectable hypothesis for {index}"
                    )
                ]
                run = ExplorationRun(
                    exploration=exploration,
                    research_run=research_run,
                    status="COMPLETED",
                    created_at=now - timedelta(minutes=index),
                    companies=company_links,
                )
                session.add(run)
                await session.flush()
                run_ids.append(run.id)

            ineligible_run = ExplorationRun(
                exploration=exploration,
                research_run=ResearchRun(
                    campaign=Campaign(
                        name="Ineligible source",
                        target_count=1,
                        max_companies_to_research=1,
                        keywords=[],
                    ),
                    status="COMPLETED",
                    companies_found=0,
                ),
                status="COMPLETED",
                created_at=now + timedelta(minutes=1),
                companies=[
                    ExplorationCompany(
                        company=ResearchCompany(name=f"No hypothesis {n}")
                    )
                    for n in range(4)
                ],
            )
            other_exploration = Exploration(
                name="Other exploration", business_context="Context"
            )
            other_company_link = ExplorationCompany(
                company=ResearchCompany(name="Other company")
            )
            other_company_link.hypotheses = [
                ExplorationHypothesis(statement="Other hypothesis")
            ]
            other_run = ExplorationRun(
                exploration=other_exploration,
                research_run=ResearchRun(
                    campaign=Campaign(
                        name="Other source",
                        target_count=1,
                        max_companies_to_research=1,
                        keywords=[],
                    ),
                    status="COMPLETED",
                    companies_found=1,
                ),
                status="COMPLETED",
                companies=[other_company_link],
            )
            session.add_all([ineligible_run, other_run])
            exploration_id = exploration.id

        async with AsyncSession(engine, expire_on_commit=False) as session:
            service = ExplorationService(session, generator=MagicMock())
            first_page = await service.list_runs(
                exploration_id, 2, 0, eligible_for_engagement=True
            )
            second_page = await service.list_runs(
                exploration_id, 2, 1, eligible_for_engagement=True
            )
            empty_page = await service.list_runs(
                exploration_id, 2, 3, eligible_for_engagement=True
            )

        assert first_page is not None and first_page.total == 3
        assert [item.id for item in first_page.items] == run_ids[:2]
        assert [item.campaign_name for item in first_page.items] == [
            "Source campaign 0",
            "Source campaign 1",
        ]
        assert [item.selected_company_count for item in first_page.items] == [3, 2]
        assert second_page is not None and second_page.total == 3
        assert [(item.id, item.selected_company_count) for item in second_page.items] == [
            (run_ids[1], 2),
            (run_ids[2], 1),
        ]
        assert empty_page is not None and empty_page.total == 3
        assert empty_page.items == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome",
    [
        "strategy",
        "zero",
        "provider",
        "timeout",
        "invalid",
        "rollback",
        "stale",
        "cancel",
    ],
)
async def test_engagement_api_to_taskiq_strategy_graph_postgres(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    entered, release = asyncio.Event(), asyncio.Event()
    deliveries: list[tuple[str, str]] = []
    worker: asyncio.Task | None = None
    calls = 0

    class Provider:
        def __init__(self, session: AsyncSession) -> None:
            self.session = session

        async def generate_structured(
            self, *, system_prompt: str, user_prompt: str, response_model: type
        ) -> object:
            nonlocal calls
            calls += 1
            assert not self.session.in_transaction()
            assert "The expansion may need integration support." in user_prompt
            entered.set()
            await release.wait()
            if outcome == "provider":
                raise RuntimeError("private provider detail")
            if outcome == "timeout":
                raise TimeoutError("private provider timeout")
            if outcome == "invalid":
                return {"strategies": [{"name": "incomplete"}]}
            return response_model(
                strategies=[]
                if outcome == "zero"
                else [
                    {
                        "name": "Integration opportunity",
                        "value_proposition": "Connect the expanded platform more easily.",
                        "outreach_angle": "Discuss integration following the expansion.",
                        "hypothesis_refs": ["H1"],
                    }
                ]
            )

    def create_generator(session: AsyncSession) -> EngagementStrategyGenerationService:
        return EngagementStrategyGenerationService(session, Provider(session))

    monkeypatch.setattr(
        engagement_graph,
        "create_configured_engagement_strategy_generation_service",
        create_generator,
    )
    if outcome == "rollback":
        create_proposed = EngagementStrategyRepository.create_proposed

        async def fail_after_flush(
            repository: EngagementStrategyRepository,
            target_id: UUID,
            items: list[StrategyInput],
        ) -> list[EngagementStrategy]:
            await create_proposed(repository, target_id, items)
            raise RuntimeError("private persistence detail")

        monkeypatch.setattr(
            EngagementStrategyRepository, "create_proposed", fail_after_flush
        )

    async def dependency():
        async with sessions() as session:
            yield EngagementService(session)

    async def publish(kind: str, run_id: str) -> None:
        assert kind == "engagement_strategy"
        async with sessions() as session:
            run = await session.get(EngagementRun, UUID(run_id))
            execution = await session.scalar(
                select(WorkflowExecution).where(
                    WorkflowExecution.run_id == UUID(run_id),
                    WorkflowExecution.workflow_type == kind,
                )
            )
            selected = await session.scalar(
                select(EngagementTargetHypothesis.exploration_hypothesis_id)
                .join(EngagementTarget)
                .where(EngagementTarget.engagement_run_id == UUID(run_id))
            )
            assert run is not None and execution is not None
            assert run.status == execution.status == "QUEUED"
            assert selected == hypothesis_id
        deliveries.append((kind, run_id))

    monkeypatch.setitem(app.dependency_overrides, get_engagement_service, dependency)
    monkeypatch.setattr(execute_workflow, "kiq", publish)
    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            async with session.begin():
                hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="The expansion may need integration support.",
                )
                session.add(hypothesis)
                await session.flush()
                hypothesis_id = hypothesis.id
            campaign = await EngagementService(session).create_campaign(
                EngagementCreate(
                    name="Engagement worker", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            path = f"/api/v1/engagements/{campaign_id}/runs"
            response = await client.post(
                path,
                json={
                    "max_strategies": 5,
                    "targets": [
                        {
                            "exploration_company_id": str(observation_id),
                            "hypothesis_ids": [str(hypothesis_id)],
                        }
                    ],
                },
            )
            assert response.status_code == 201
            payload = response.json()
            run_id, target_id = UUID(payload["id"]), UUID(payload["targets"][0]["id"])
            assert deliveries == [("engagement_strategy", str(run_id))]
            assert payload["status"] == "QUEUED" and payload["started_at"] is None
            context = SimpleNamespace(
                state=SimpleNamespace(database_session_factory=sessions),
                message=SimpleNamespace(task_id="strategy-delivery"),
            )
            async with asyncio.timeout(10):
                worker = asyncio.create_task(
                    execute_workflow.original_func(*deliveries[0], context)
                )
                await entered.wait()
                await execute_workflow.original_func(*deliveries[0], context)
                assert calls == 1
                assert (await client.delete(f"{path}/{run_id}")).status_code == 409
                async with sessions() as session:
                    target = await session.get(EngagementTarget, target_id)
                    assert target is not None and target.status == "RUNNING"
                    assert target.completed_at is None
                if outcome == "stale":
                    result = await reconcile_taskiq_runs_once(
                        sessions, now=datetime.now(UTC) + timedelta(days=1)
                    )
                    assert result.running_failed == 1
                if outcome == "cancel":
                    worker.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await worker
                else:
                    release.set()
                    if outcome in {"strategy", "zero"}:
                        await worker
                    else:
                        with pytest.raises(
                            RuntimeError, match="Engagement Strategy workflow failed"
                        ):
                            await worker
                await execute_workflow.original_func(*deliveries[0], context)
                assert calls == 1

            expected = {
                "strategy": "COMPLETED",
                "zero": "COMPLETED",
                "cancel": "CANCELLED",
            }.get(outcome, "FAILED")
            details = await client.get(f"{path}/{run_id}")
            assert details.status_code == 200
            assert details.json()["status"] == expected
            assert "private" not in details.text
            async with sessions() as session:
                run = await session.get(EngagementRun, run_id)
                target = await session.get(EngagementTarget, target_id)
                execution = await session.scalar(
                    select(WorkflowExecution).where(WorkflowExecution.run_id == run_id)
                )
                assert run is not None and target is not None and execution is not None
                assert run.status == target.status == execution.status == expected
                assert (
                    run.started_at
                    == target.started_at
                    == execution.started_at
                    is not None
                )
                assert run.completed_at == target.completed_at == execution.completed_at
                assert (
                    run.completed_at is not None and run.completed_at >= run.started_at
                )
                if expected == "FAILED":
                    assert (
                        run.error_message and target.error_message == run.error_message
                    )
                strategies = await EngagementStrategyRepository(session).list_by_target(
                    target_id
                )
                if outcome == "strategy":
                    (strategy,) = strategies
                    assert strategy.status == "PROPOSED"
                    assert await EngagementStrategyRepository(
                        session
                    ).hypothesis_ids_for_strategy(strategy.id) == {hypothesis_id}
                else:
                    assert strategies == []
                execution_id = execution.id
            if outcome == "zero":
                assert (await client.delete(f"{path}/{run_id}")).status_code == 204
                async with sessions() as session:
                    assert (
                        await session.get(WorkflowExecution, execution_id) is not None
                    )
            if outcome == "stale":
                async with sessions() as session:
                    with pytest.raises(ExecutionOwnershipLostError):
                        await EngagementService(session).save_proposed_strategies(
                            target_id, [], execution_id=execution_id
                        )
    finally:
        if worker is not None and not worker.done():
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("publication", "compensation_fails", "status_code", "expected_state"),
    [
        ("success", False, 201, "QUEUED"),
        ("definitive", False, 503, "FAILED"),
        ("ambiguous", False, 503, "QUEUED"),
        ("definitive", True, 503, "QUEUED"),
    ],
)
async def test_strategy_run_publication_is_service_owned_and_compensated_postgres(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    publication: str,
    compensation_fails: bool,
    status_code: int,
    expected_state: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    request_sessions: list[int] = []
    published_run_ids: list[UUID] = []
    calls = 0

    async def request_session_dependency():
        async with sessions() as session:
            request_sessions.append(id(session))
            yield session

    async def publish(workflow_type: str, raw_run_id: str) -> None:
        nonlocal calls
        calls += 1
        run_id = UUID(raw_run_id)
        assert workflow_type == WorkflowType.ENGAGEMENT_STRATEGY.value
        async with sessions() as observer:
            run = await observer.get(EngagementRun, run_id)
            execution = await observer.scalar(
                select(WorkflowExecution).where(
                    WorkflowExecution.workflow_type == workflow_type,
                    WorkflowExecution.run_id == run_id,
                )
            )
            assert run is not None and execution is not None
            assert run.status == execution.status == "QUEUED"
            published_run_ids.append(run_id)
        if publication == "definitive":
            error = SendTaskError()
            error.__cause__ = ResponseError("broker rejected message")
            raise error
        if publication == "ambiguous":
            raise TimeoutError("broker response was lost")

    async def fail_compensation(_service, _run_id: UUID) -> bool:
        raise RuntimeError("Injected compensation failure")

    monkeypatch.setitem(
        app.dependency_overrides, get_session, request_session_dependency
    )
    monkeypatch.setattr(execute_workflow, "kiq", publish)
    if compensation_fails:
        monkeypatch.setattr(
            EngagementService, "fail_queued_execution", fail_compensation
        )
    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            hypothesis_id = await hypothesis_for(session, observation_id)
            campaign = await EngagementService(session).create_campaign(
                EngagementCreate(
                    name="Queue transaction", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                f"/api/v1/engagements/{campaign_id}/runs",
                json={
                    "targets": [
                        {
                            "exploration_company_id": str(observation_id),
                            "hypothesis_ids": [str(hypothesis_id)],
                        }
                    ]
                },
            )
        assert response.status_code == status_code
        assert calls == 1
        assert len(request_sessions) == 1
        assert len(published_run_ids) == 1
        run_id = published_run_ids[0]
        async with sessions() as observer:
            run = await observer.get(EngagementRun, run_id)
            execution = await observer.scalar(
                select(WorkflowExecution).where(WorkflowExecution.run_id == run_id)
            )
            assert run is not None and execution is not None
            assert run.status == execution.status == expected_state
            if expected_state == "FAILED":
                assert run.error_message == "Execution could not be scheduled"
                assert execution.completed_at is not None
            else:
                assert run.error_message is None
                assert execution.completed_at is None
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_engagement_strategy_write_holds_ownership_through_commit_postgres(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    workflow = WorkflowType.ENGAGEMENT_STRATEGY
    flushed, release = asyncio.Event(), asyncio.Event()
    reconcile_pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()
    create_proposed = EngagementStrategyRepository.create_proposed

    async def pause_after_flush(
        repository: EngagementStrategyRepository,
        target_id: UUID,
        items: list[StrategyInput],
    ) -> list[EngagementStrategy]:
        created = await create_proposed(repository, target_id, items)
        flushed.set()
        await release.wait()
        return created

    monkeypatch.setattr(
        EngagementStrategyRepository, "create_proposed", pause_after_flush
    )
    try:
        async with sessions() as session:
            async with session.begin():
                cutoff = datetime.now(UTC)
                await WorkflowExecutionRepository(session).fail_stale(
                    queued_before=cutoff, running_before=cutoff
                )
            (exploration_id, observation_id), _ = await create_observations(session)
            service = EngagementService(session)
            campaign = await service.create_campaign(
                EngagementCreate(
                    name="Execution lock test", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            prepared = await service.prepare_queued_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [
                                await hypothesis_for(session, observation_id)
                            ],
                        }
                    ],
                )
            )
            run_id, target_id = prepared.run.id, prepared.targets[0].id
        claim = await claim_workflow_run(sessions, workflow, run_id)
        assert claim.execution_id is not None

        async def save() -> list[EngagementStrategy]:
            async with sessions() as session:
                return await EngagementService(session).save_proposed_strategies(
                    target_id,
                    [
                        StrategyInput(
                            name="Attempt",
                            value_proposition="Benefit",
                            outreach_angle="Angle",
                        )
                    ],
                    execution_id=claim.execution_id,
                )

        async def reconcile() -> tuple[int, int]:
            async with sessions() as session, session.begin():
                reconcile_pid.set_result(
                    await session.scalar(select(func.pg_backend_pid()))
                )
                future = datetime.now(UTC) + timedelta(days=1)
                return await WorkflowExecutionRepository(session).fail_stale(
                    queued_before=future, running_before=future
                )

        async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
            pending_save = tasks.create_task(save())
            await flushed.wait()
            pending_stale = tasks.create_task(reconcile())
            pid = await reconcile_pid
            async with sessions() as observer:
                while not await observer.scalar(select(func.pg_blocking_pids(pid))):
                    await asyncio.sleep(0.01)
            async with sessions() as session:
                with pytest.raises(
                    EngagementConflictError, match="execution is active"
                ):
                    await EngagementService(session).delete_run(campaign_id, run_id)
            release.set()
        (strategy,) = pending_save.result()
        assert pending_stale.result() == (0, 1)
        async with sessions() as session:
            assert await session.get(EngagementStrategy, strategy.id) is not None
            run = await session.get(EngagementRun, run_id)
            assert run is not None and run.status == "FAILED"
        async with sessions() as session:
            with pytest.raises(EngagementConflictError, match="Strategies exist"):
                await EngagementService(session).delete_run(campaign_id, run_id)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "expected_run_status"),
    [
        ("COMPLETED", "COMPLETED"),
        ("PARTIAL", "PARTIALLY_COMPLETED"),
        ("FAILED", "FAILED"),
        ("CANCELLED", "CANCELLED"),
        ("stale", "FAILED"),
    ],
)
async def test_engagement_shared_lifecycle_fences_claims_and_terminal_updates(
    migrated_database_url: str, outcome: str, expected_run_status: str
) -> None:
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    workflow = WorkflowType.ENGAGEMENT_STRATEGY
    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            service = EngagementService(session)
            campaign = await service.create_campaign(
                EngagementCreate(name="Shared lifecycle", exploration_id=exploration_id)
            )
            data = EngagementRunCreate(
                engagement_id=campaign.id,
                targets=[
                    {
                        "exploration_company_id": observation_id,
                        "hypothesis_ids": [
                            await hypothesis_for(session, observation_id)
                        ],
                    }
                ],
            )
            # Public creation leaves a deletable Run until a real adapter is available.
            saved = await service.create_run(data)
            missing = await claim_workflow_run(sessions, workflow, saved.run.id)
            assert missing.outcome is WorkflowExecutionClaimOutcome.NOT_FOUND
            assert await service.delete_run(campaign.id, saved.run.id)
            run_id = (await service.prepare_queued_run(data)).run.id

        claims = await asyncio.gather(
            claim_workflow_run(sessions, workflow, run_id),
            claim_workflow_run(sessions, workflow, run_id),
        )
        assert {claim.outcome for claim in claims} == {
            WorkflowExecutionClaimOutcome.CLAIMED,
            WorkflowExecutionClaimOutcome.NOT_CLAIMABLE,
        }
        execution_id = next(
            claim.execution_id for claim in claims if claim.execution_id
        )
        assert await heartbeat_workflow_run(sessions, workflow, run_id, execution_id)
        assert not await transition_workflow_run(
            sessions, workflow, uuid4(), execution_id, "COMPLETED"
        )
        with pytest.raises(ValueError, match="terminal status"):
            await transition_workflow_run(
                sessions, workflow, run_id, execution_id, "QUEUED"
            )
        async with sessions() as session:
            assert not await EngagementService(session).fail_queued_execution(run_id)
            run = await session.get(EngagementRun, run_id)
            execution = await session.get(WorkflowExecution, execution_id)
            assert run is not None and execution is not None
            assert run.status == execution.status == "RUNNING"
            started_at = run.started_at
            assert started_at == execution.started_at is not None
            assert (
                execution.heartbeat_at is not None
                and execution.heartbeat_at >= started_at
            )
            assert run.completed_at is execution.completed_at is None

        if outcome == "stale":
            result = await reconcile_taskiq_runs_once(
                sessions, now=datetime.now(UTC) + timedelta(days=1)
            )
            assert result.running_failed == 1
        else:
            assert await transition_workflow_run(
                sessions,
                workflow,
                run_id,
                execution_id,
                outcome,
                error="private provider input",
            )
        assert not await transition_workflow_run(
            sessions, workflow, run_id, execution_id, "COMPLETED"
        )
        assert not await heartbeat_workflow_run(
            sessions, workflow, run_id, execution_id
        )
        claim = await claim_workflow_run(sessions, workflow, run_id)
        assert claim.outcome is WorkflowExecutionClaimOutcome.NOT_CLAIMABLE
        async with sessions() as session:
            run = await session.get(EngagementRun, run_id)
            execution = await session.get(WorkflowExecution, execution_id)
            assert run is not None and execution is not None
            assert run.status == expected_run_status
            assert execution.status == ("FAILED" if outcome == "stale" else outcome)
            assert run.started_at == execution.started_at == started_at
            assert run.completed_at == execution.completed_at is not None
            assert run.error_message == {
                "FAILED": "Engagement Strategy execution failed",
                "stale": "Engagement Strategy execution became stale",
            }.get(outcome)
    finally:
        await engine.dispose()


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
                TEST_HYPOTHESIS_IDS.update(
                    {
                        observation.id: hypothesis.id
                        for observation, hypothesis in zip(
                            observations, hypotheses, strict=True
                        )
                    }
                )

            engagement_service = EngagementService(
                session, settings=Settings(engagement_max_strategies=5)
            )
            engagement = await engagement_service.create_campaign(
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
                        targets=[
                            {
                                "exploration_company_id": uuid4(),
                                "hypothesis_ids": [uuid4()],
                            }
                        ],
                    )
                )
            async with session.begin():
                assert (await engagement_service.list_run_summaries(engagement_id, 100, 0)).items == []
            started = await engagement_service.create_run(
                EngagementRunCreate(
                    engagement_id=engagement_id,
                    targets=[
                        {
                            "exploration_company_id": observation_ids[0],
                            "hypothesis_ids": [hypothesis_ids[0]],
                        }
                    ],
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
                        targets=[
                            {
                                "exploration_company_id": observation_ids[0],
                                "hypothesis_ids": [hypothesis_ids[0]],
                            }
                        ],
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
                targets = await engagement_service.list_targets(engagement_id, run_id)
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
                        targets=[
                            {
                                "exploration_company_id": observation_ids[0],
                                "hypothesis_ids": [
                                    await hypothesis_for(session, observation_ids[0])
                                ],
                            }
                        ],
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
                        targets=[
                            {
                                "exploration_company_id": observation_ids[1],
                                "hypothesis_ids": [
                                    await hypothesis_for(session, observation_ids[1])
                                ],
                            }
                        ],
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

            updated_engagement = await engagement_service.update_campaign(
                engagement_id, EngagementUpdate(name="Renamed engagement")
            )
            assert updated_engagement is not None
            assert updated_engagement.name == "Renamed engagement"
            with pytest.raises(EngagementConflictError):
                await engagement_service.update_campaign(
                    engagement_id,
                    EngagementUpdate(exploration_id=exploration_ids[1]),
                )

            contact_service = EngagementContactService(session)
            discovery = await contact_service.create_discovery_run(
                ContactDiscoveryRunCreate(
                    engagement_strategy_id=strategy_ids[0],
                ),
                engagement_id=engagement_id,
                engagement_run_id=run_id,
            )
            discovery_id = discovery.id
            assert discovery.status == "QUEUED"
            assert discovery.engagement_strategy_id == strategy_ids[0]
            assert discovery.started_at is None
            assert discovery.completed_at is None
            repeat_discovery = await contact_service.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=strategy_ids[0]),
                engagement_id=engagement_id,
                engagement_run_id=run_id,
            )
            repeat_discovery_id = repeat_discovery.id
            assert repeat_discovery_id != discovery_id
            (repeat_contact,) = await contact_service.create_contacts(
                repeat_discovery_id,
                [
                    ContactCreate(
                        full_name="Example Contact", verification_status="UNVERIFIED"
                    )
                ],
            )
            assert repeat_contact.created_at.utcoffset() is not None
            async with session.begin():
                assert await contact_service.get_discovery_run(discovery_id)
                assert await contact_service.list_discovery_runs(
                    strategy_ids[0], engagement_id=engagement_id, engagement_run_id=run_id
                )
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
            draft = await persist_test_draft(
                session,
                contact_id,
                OutreachDraftCreate(
                    message_type="INITIAL",
                    channel="EMAIL",
                    subject="A relevant introduction",
                    body="A personalized message body.",
                ),
            )
            draft_id = draft.id
            async with session.begin():
                assert await contact_service.get_contact(discovery_id, contact_id)
                assert await contact_service.list_contacts(discovery_id)
                assert await contact_service.get_nested_draft(
                    engagement_id, run_id, strategy_ids[0], discovery_id, draft_id
                )
                assert await contact_service.list_nested_drafts(
                    engagement_id,
                    run_id,
                    strategy_ids[0],
                    discovery_id,
                    limit=50,
                    offset=0,
                )
            updated_draft = await contact_service.update_nested_draft(
                engagement_id,
                run_id,
                strategy_ids[0],
                discovery_id,
                draft_id,
                OutreachDraftUpdate(body="Edited message body."),
            )
            assert updated_draft is not None
            assert updated_draft.body == "Edited message body."

            async with session.begin():
                saved_discovery = await session.get(
                    EngagementContactDiscoveryRun, discovery_id
                )
                assert saved_discovery is not None
                saved_discovery.status = "COMPLETED"
                await session.flush()

            class FakeOutreachProvider:
                async def generate_structured(self, *, response_model, **_kwargs):
                    assert not session.in_transaction()
                    return response_model(
                        subject="A supported introduction",
                        body="Would a short conversation be useful?",
                    )

            outreach_service = EngagementOutreachGenerationService(
                session, FakeOutreachProvider()
            )
            generated = await outreach_service.generate(
                OutreachGenerationRequest(
                    contact_discovery_run_id=discovery_id,
                    contact_ids=[contact_id],
                    message_type="INITIAL",
                    channel="EMAIL",
                )
            )
            assert generated.successful_count == 1
            generated_draft_id = generated.results[0].draft_id
            assert generated_draft_id is not None
            async with session.begin():
                saved_generated_draft = await contact_service.get_nested_draft(
                    engagement_id,
                    run_id,
                    strategy_ids[0],
                    discovery_id,
                    generated_draft_id,
                )
                assert saved_generated_draft is not None
                assert (
                    (await contact_service.list_nested_drafts(
                        engagement_id,
                        run_id,
                        strategy_ids[0],
                        discovery_id,
                        limit=50,
                        offset=0,
                    ))[1]
                    == 2
                )
            run_drafts, run_draft_count = await contact_service.list_nested_drafts(
                engagement_id,
                run_id,
                strategy_ids[0],
                discovery_id,
                limit=1,
                offset=0,
            )
            all_drafts, all_draft_count = await contact_service.list_nested_drafts(
                engagement_id,
                run_id,
                strategy_ids[0],
                discovery_id,
                limit=50,
                offset=0,
            )
            assert all_draft_count == 2
            assert run_draft_count == 2
            assert len(run_drafts) == 1
            assert (
                run_drafts[0].id
                == max(
                    all_drafts,
                    key=lambda item: (item.created_at, str(item.id)),
                ).id
            )
            assert await contact_service.get_nested_draft(
                engagement_id,
                run_id,
                strategy_ids[0],
                discovery_id,
                generated_draft_id,
            )
            batch_loaded_drafts = await contact_service._contacts.get_drafts_for_run_ids(
                discovery_id, [generated_draft_id]
            )
            assert [item.id for item in batch_loaded_drafts] == [generated_draft_id]
            assert await contact_service.list_nested_drafts(
                engagement_id,
                run_id,
                strategy_ids[0],
                repeat_discovery_id,
                limit=10,
                offset=0,
            ) == ([], 0)

            await session.commit()
            edited_generated_draft = await contact_service.update_nested_draft(
                engagement_id,
                run_id,
                strategy_ids[0],
                discovery_id,
                generated_draft_id,
                OutreachDraftUpdate(subject="Edited subject"),
            )
            assert edited_generated_draft is not None
            assert edited_generated_draft.subject == "Edited subject"

            with pytest.raises(EngagementConflictError):
                await contact_service.delete_contact(discovery_id, contact_id)
            with pytest.raises(EngagementConflictError):
                await contact_service.delete_discovery_run(discovery_id)
            with pytest.raises(
                EngagementConflictError, match="Contact Discovery history"
            ):
                await engagement_service.delete_run(engagement_id, run_id)
            with pytest.raises(EngagementConflictError):
                await engagement_service.delete(engagement_id)

            assert await contact_service.delete_nested_draft(
                engagement_id, run_id, strategy_ids[0], discovery_id, draft_id
            )
            assert generated_draft_id is not None
            assert await contact_service.delete_nested_draft(
                engagement_id,
                run_id,
                strategy_ids[0],
                discovery_id,
                generated_draft_id,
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
                campaign = await service.create_campaign(
                    EngagementCreate(
                        name="Deletion guard", exploration_id=exploration_id
                    )
                )
                campaign_id = campaign.id
                hypothesis_id = hypothesis.id
                run_with_strategy = await service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[
                            {
                                "exploration_company_id": observation_id,
                                "hypothesis_ids": [hypothesis_id],
                            }
                        ],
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
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(EngagementStrategyHypothesis)
                            .where(
                                EngagementStrategyHypothesis.engagement_strategy_id
                                == strategy_ids[0]
                            )
                        )
                        == 1
                    )
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(EngagementStrategy)
                            .where(EngagementStrategy.id.in_(strategy_ids))
                        )
                        == 2
                    )

                empty_run = await service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[
                            {
                                "exploration_company_id": observation_id,
                                "hypothesis_ids": [hypothesis_id],
                            }
                        ],
                    )
                )
                empty_target_id = empty_run.targets[0].id
                assert await service.delete_run(campaign_id, empty_run.run.id)
                async with session.begin():
                    assert await session.get(EngagementRun, empty_run.run.id) is None
                    assert await session.get(EngagementTarget, empty_target_id) is None
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(EngagementTargetHypothesis)
                            .where(
                                EngagementTargetHypothesis.engagement_target_id
                                == empty_target_id
                            )
                        )
                        == 0
                    )

            await outer_transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_discovery_engine_preserves_run_history_and_rolls_back_failed_batch(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from virtual_company.repositories.engagement_contact import (
        EngagementContactRepository,
    )

    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    url = "https://original.example/leadership"
    other_url = "https://other.example/leadership"
    corroborating_url = "https://original.example/z-bio"
    fetched_url = "https://original.example/leadership/?team=Engineering%20R%26D&x"
    first_profile = "https://www.linkedin.com/in/jo-rivera-one"
    second_profile = "https://www.linkedin.com/in/jo-rivera-two"
    discovery_reason = "The documented CTO role could evaluate platform integration."
    excerpts = {
        url: (
            f"Jo Rivera is CTO at Original. Jo Rivera's LinkedIn profile: {first_profile}. "
            "Jo Rivera's business email: jo@original.example."
        ),
        other_url: (
            f"Jo Rivera is CTO at Original. Jo Rivera's LinkedIn profile: {second_profile}. "
            "Morgan Lee's email: morgan@original.example."
        ),
        corroborating_url: (
            f"Jo Rivera is CTO at Original. Jo Rivera's LinkedIn profile: {first_profile}."
        ),
    }
    search, fetch, extraction = (
        SimpleNamespace(**{method: AsyncMock()})
        for method in ("search", "fetch", "generate_structured")
    )
    search.search.return_value = SearchResponse(
        results=[SearchResult(url=source, title="Leadership") for source in excerpts]
    )
    fetch.fetch.side_effect = lambda source: WebPage(
        url=source,
        final_url=fetched_url if source == url else source,
        content=excerpts[source],
    )

    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            async with session.begin():
                observation = await session.get(ExplorationCompany, observation_id)
                assert observation is not None
                company = await session.get(ResearchCompany, observation.company_id)
                assert company is not None
                company.domain = "original.example"
                hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="The expansion may need integration.",
                )
                session.add(hypothesis)
                await session.flush()
                hypothesis_id = hypothesis.id
            service = EngagementService(session)
            campaign = await service.create_campaign(
                EngagementCreate(
                    name="Integration campaign", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            prepared = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
                )
            )
            run_id = prepared.run.id
            proposals = await service.save_proposed_strategies(
                prepared.targets[0].id,
                [
                    StrategyInput(
                        name=f"Technology strategy {index}",
                        value_proposition="Simplify platform integration",
                        outreach_angle="Discuss the expansion",
                        target_roles=(
                            [
                                {
                                    "role": "Chief Technology Officer",
                                    "priority": 1,
                                    "reason": "Architecture",
                                }
                            ]
                            if index == 0
                            else []
                        ),
                        hypothesis_ids=[hypothesis_id],
                    )
                    for index in range(2)
                ],
            )
            strategy_id, second_strategy_id = (item.id for item in proposals)
            await service.approve_strategy(campaign_id, run_id, strategy_id)
            discovery_runs = EngagementContactService(session)
            data = ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id)
            first, second, third, fourth = [
                (
                    await discovery_runs.create_discovery_run(
                        data, engagement_id=campaign_id, engagement_run_id=run_id
                    )
                ).id
                for _ in range(4)
            ]
            scheduled_run = (
                await discovery_runs.create_discovery_run(
                    data, engagement_id=campaign_id, engagement_run_id=run_id
                )
            ).id

            async def assert_committed_before_publish(workflow_type, published_run_id):
                assert workflow_type == WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value
                assert published_run_id == str(scheduled_run)
                async with sessions() as observer:
                    discovery = await observer.get(
                        EngagementContactDiscoveryRun, scheduled_run
                    )
                    execution = await observer.scalar(
                        select(WorkflowExecution).where(
                            WorkflowExecution.workflow_type == workflow_type,
                            WorkflowExecution.run_id == scheduled_run,
                        )
                    )
                    assert discovery is not None and discovery.status == "QUEUED"
                    assert execution is not None and execution.status == "QUEUED"

            monkeypatch.setattr(
                execute_workflow, "kiq", assert_committed_before_publish
            )
            schedule_result = await discovery_runs.schedule_discovery_run(
                scheduled_run,
                strategy_id,
                engagement_id=campaign_id,
                engagement_run_id=run_id,
            )
            assert schedule_result.id == scheduled_run
            assert schedule_result.engagement_strategy_id == strategy_id
            assert schedule_result.status.value == "QUEUED"
            assert schedule_result.workflow_execution_id is not None
            async with sessions() as observer:
                persisted = await observer.get(
                    EngagementContactDiscoveryRun, scheduled_run
                )
                assert persisted is not None
                assert schedule_result.created_at == persisted.created_at
                assert schedule_result.updated_at == persisted.updated_at
            claim = await claim_workflow_run(
                sessions, WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY, scheduled_run
            )
            assert claim.outcome is WorkflowExecutionClaimOutcome.CLAIMED
            assert claim.execution_id is not None
            async with sessions() as observer:
                discovery = await observer.get(
                    EngagementContactDiscoveryRun, scheduled_run
                )
                execution = await observer.scalar(
                    select(WorkflowExecution).where(
                        WorkflowExecution.workflow_type
                        == WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value,
                        WorkflowExecution.run_id == scheduled_run,
                    )
                )
                assert discovery is not None and discovery.status == "RUNNING"
                assert execution is not None and execution.status == "RUNNING"
                assert discovery.started_at == execution.started_at
            assert await transition_workflow_run(
                sessions,
                WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY,
                scheduled_run,
                claim.execution_id,
                "COMPLETED",
            )
            with pytest.raises(EngagementConflictError, match="not eligible"):
                await discovery_runs.schedule_discovery_run(
                    scheduled_run,
                    strategy_id,
                    engagement_id=campaign_id,
                    engagement_run_id=run_id,
                )
            empty_role_data = ContactDiscoveryRunCreate(
                engagement_strategy_id=second_strategy_id
            )
            with pytest.raises(EngagementConflictError, match="approved strategy"):
                await discovery_runs.create_discovery_run(
                    empty_role_data,
                    engagement_id=campaign_id,
                    engagement_run_id=run_id,
                )
            async with session.begin():
                empty_role_strategy = await session.get(
                    EngagementStrategy, second_strategy_id
                )
                assert empty_role_strategy is not None
                empty_role_strategy.status = "APPROVED"
            with pytest.raises(ContactDiscoveryTargetRolesRequiredError):
                await discovery_runs.create_discovery_run(
                    empty_role_data,
                    engagement_id=campaign_id,
                    engagement_run_id=run_id,
                )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(EngagementContactDiscoveryRun)
                    .where(
                        EngagementContactDiscoveryRun.engagement_strategy_id
                        == second_strategy_id
                    )
                )
                == 0
            )
            await session.rollback()
            async with session.begin():
                empty_role_strategy = await session.get(
                    EngagementStrategy, second_strategy_id
                )
                assert empty_role_strategy is not None
                empty_role_strategy.status = "PROPOSED"

            # A valid relational row can still refer to an ineligible Strategy.
            async with session.begin():
                ineligible = await EngagementContactRepository(
                    session
                ).create_discovery_run(
                    ContactDiscoveryRunCreate(engagement_strategy_id=second_strategy_id)
                )
                ineligible_id = ineligible.id

            async def extract(**kwargs):
                assert not session.in_transaction()
                assert "Integration campaign" in kwargs["user_prompt"]
                assert "Simplify platform integration" in kwargs["user_prompt"]
                assert "The expansion may need integration." in kwargs["user_prompt"]
                excerpt = json.loads(kwargs["user_prompt"])["public_page"]
                return {
                    "contacts": [
                        {
                            "full_name": "Jo Rivera",
                            "job_title": "CTO",
                            "matched_target_role_ref": "r1",
                            "reason": discovery_reason,
                            "excerpt": excerpt,
                            "linkedin_url": first_profile
                            if first_profile in excerpt
                            else second_profile,
                            "email": "jo@original.example"
                            if excerpt == excerpts[url]
                            else "morgan@original.example",
                        },
                    ]
                }

            async def generate_queries(**kwargs: object) -> dict[str, object]:
                assert not session.in_transaction()
                return {"queries": [{
                    "query": "Original technology executive architecture",
                    "target_role_refs": ["r1"],
                    "priority": 1,
                    "reason": "Looks for the technical evaluator for an integration.",
                }]}

            query_generation = SimpleNamespace(
                generate_structured=AsyncMock(side_effect=generate_queries)
            )
            extraction.generate_structured.side_effect = extract

            async def rank(*, user_prompt: str, **kwargs: object) -> dict[str, object]:
                assert not session.in_transaction()
                candidates = json.loads(user_prompt)["candidates"]
                assert [item["source_url"] for item in candidates] == [fetched_url, other_url]
                assert [item["has_business_email"] for item in candidates] == [True, False]
                return {
                    "ranked_contacts": [
                        {"contact_ref": "c2", "reason": "Prioritize this introduction."},
                        {"contact_ref": "c1", "reason": "Can also evaluate the integration."},
                    ],
                }

            ranking = SimpleNamespace(generate_structured=AsyncMock(side_effect=rank))
            source_ranking = SimpleNamespace(generate_structured=AsyncMock())
            discovery = EngagementContactDiscoveryService(
                session, search=search, fetch=fetch, extraction=extraction,
                query_generation=query_generation, ranking=ranking, source_ranking=source_ranking,
            )
            with pytest.raises(EngagementConflictError, match="approved Strategy"):
                await discovery.discover_contacts_for_strategy(
                    second_strategy_id, ineligible_id
                )
            with pytest.raises(EngagementOwnershipError, match="another Strategy"):
                await discovery.discover_contacts_for_strategy(
                    second_strategy_id, first
                )
            search.search.assert_not_awaited()
            query_generation.generate_structured.assert_not_awaited()

            (
                first_namesake,
                first_contact,
            ) = await discovery.discover_contacts_for_strategy(strategy_id, first)
            (
                second_namesake,
                second_contact,
            ) = await discovery.discover_contacts_for_strategy(strategy_id, second)
            source_ranking.generate_structured.assert_not_awaited()
            assert first_contact.id != second_contact.id
            assert first_namesake.id != second_namesake.id
            first_ids = (first_namesake.id, first_contact.id)
            assert first_contact.email == second_contact.email == "jo@original.example"
            assert (
                first_contact.source_urls
                == second_contact.source_urls
                == [
                    {
                        "url": source,
                        "description": "Page lists Jo Rivera as CTO at Original.",
                    }
                    for source in (fetched_url, corroborating_url)
                ]
            )
            assert first_namesake.email is second_namesake.email is None
            with pytest.raises(EngagementConflictError, match="already has contacts"):
                await discovery.discover_contacts_for_strategy(strategy_id, first)

            create_contacts = EngagementContactRepository.create_contacts

            async def fail_after_flush(repository, discovery_run_id, batch):
                assert [contact.linkedin_url for contact in batch] == [
                    second_profile, first_profile
                ]
                await create_contacts(repository, discovery_run_id, batch)
                raise RuntimeError("Injected contact write failure")

            with monkeypatch.context() as patches:
                patches.setattr(
                    EngagementContactRepository, "create_contacts", fail_after_flush
                )
                with pytest.raises(
                    RuntimeError, match="Injected contact write failure"
                ):
                    await discovery.discover_contacts_for_strategy(strategy_id, third)
            with pytest.raises(ExecutionOwnershipLostError):
                await discovery.discover_contacts_for_strategy(
                    strategy_id, third, execution_id=uuid4()
                )
            search.search.return_value = SearchResponse(results=[])
            assert (
                await discovery.discover_contacts_for_strategy(strategy_id, fourth)
                == []
            )
            assert query_generation.generate_structured.await_count == 5
            assert ranking.generate_structured.await_count == 4

        async with sessions() as observer:
            readback = await EngagementContactRepository(observer).list_contacts(first)
            assert readback[0].created_at == readback[1].created_at
            assert [item.id for item in readback] == list(first_ids)
            contacts = list(
                await observer.scalars(
                    select(EngagementContact).where(
                        EngagementContact.discovery_run_id.in_(
                            (first, second, third, fourth)
                        )
                    )
                )
            )
            assert {item.discovery_run_id for item in contacts} == {first, second}
            assert len(contacts) == 4
            assert all(item.job_title == "CTO" for item in contacts)
            assert all(item.discovery_reason == discovery_reason for item in contacts)
            for discovery_run_id in (first, second):
                run_contacts = {
                    item.linkedin_url: item
                    for item in contacts
                    if item.discovery_run_id == discovery_run_id
                }
                assert set(run_contacts) == {first_profile, second_profile}
                assert run_contacts[first_profile].email == "jo@original.example"
                assert [
                    source["url"] for source in run_contacts[first_profile].source_urls
                ] == [
                    fetched_url,
                    corroborating_url,
                ]
                assert run_contacts[second_profile].email is None
                assert run_contacts[second_profile].source_urls == [
                    {
                        "url": other_url,
                        "description": "Page lists Jo Rivera as CTO at Original.",
                    }
                ]
            empty = await observer.get(EngagementContactDiscoveryRun, fourth)
            assert empty is not None and empty.status == "QUEUED"
            assert empty.started_at is empty.completed_at is None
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
            campaign = await service.create_campaign(
                EngagementCreate(
                    name="Strategy management", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            hypothesis_id = hypothesis.id
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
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
                        target_roles=[
                            {
                                "role": "CTO",
                                "priority": 1,
                                "reason": "Technical decisions",
                            }
                        ],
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
                assert (
                    detail.hypothesis_associations[0].exploration_hypothesis.id
                    == hypothesis_id
                )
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
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(EngagementStrategyHypothesis)
                        .where(
                            EngagementStrategyHypothesis.engagement_strategy_id
                            == second_id
                        )
                    )
                    == 0
                )
                assert (
                    await session.get(ExplorationHypothesis, hypothesis_id) is not None
                )
                assert await session.get(EngagementTarget, target_id) is not None
                assert await session.get(EngagementRun, run_id) is not None

            contact_service = EngagementContactService(session)
            discovery = await contact_service.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=first_id),
                engagement_id=campaign_id,
                engagement_run_id=run_id,
            )
            discovery_id = discovery.id
            assert discovery.status == "QUEUED"
            async with session.begin():
                assert await contact_service.list_contacts(discovery_id) == []
            with pytest.raises(
                EngagementConflictError, match="Contact Discovery history"
            ):
                await service.delete_strategy(campaign_id, run_id, first_id)
            with pytest.raises(
                EngagementConflictError, match="Contact Discovery history"
            ):
                await service.delete_run(campaign_id, run_id)
            async with session.begin():
                assert await session.get(EngagementStrategy, first_id) is not None
                assert await session.get(EngagementTarget, target_id) is not None
                assert await session.get(EngagementRun, run_id) is not None
                assert (
                    await session.get(EngagementContactDiscoveryRun, discovery_id)
                    is not None
                )

            empty_run = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [
                                await hypothesis_for(session, observation_id)
                            ],
                        }
                    ],
                )
            )
            (unblocked_strategy,) = await service.save_proposed_strategies(
                empty_run.targets[0].id,
                [
                    StrategyInput(
                        name="Removable",
                        value_proposition="Benefit",
                        outreach_angle="Angle",
                    )
                ],
            )
            assert await service.delete_strategy(
                campaign_id, empty_run.run.id, unblocked_strategy.id
            )
            assert await service.delete_run(campaign_id, empty_run.run.id)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "expected_status"),
    [("approve", "APPROVED"), ("discard", "DISCARDED")],
)
async def test_strategy_transition_api_returns_persisted_response_postgres(
    migrated_database_url: str,
    operation: str,
    expected_status: str,
) -> None:
    """Real endpoint projection must not trigger implicit async ORM loading."""
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def request_session_dependency():
        async with sessions() as session:
            yield session

    previous_override = app.dependency_overrides.get(get_session)
    app.dependency_overrides[get_session] = request_session_dependency
    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            async with session.begin():
                hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="A persisted transition regression hypothesis",
                )
                session.add(hypothesis)
                await session.flush()
                hypothesis_id = hypothesis.id
            service = EngagementService(session)
            campaign = await service.create_campaign(
                EngagementCreate(
                    name=f"Strategy {operation} API regression",
                    exploration_id=exploration_id,
                )
            )
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign.id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
                )
            )
            (strategy,) = await service.save_proposed_strategies(
                started.targets[0].id,
                [
                    StrategyInput(
                        name="API transition response",
                        value_proposition="Return the persisted lifecycle state",
                        outreach_angle="Keep response projection fully loaded",
                        target_roles=[
                            {
                                "role": "CTO",
                                "priority": 1,
                                "reason": "Technical decision maker",
                            }
                        ],
                        hypothesis_ids=[hypothesis_id],
                    )
                ],
            )
            campaign_id = campaign.id
            run_id = started.run.id
            strategy_id = strategy.id

        endpoint = (
            f"/api/v1/engagements/{campaign_id}/runs/{run_id}"
            f"/strategies/{strategy_id}/{operation}"
        )
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            response = await client.post(endpoint)

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["id"] == str(strategy_id)
        assert payload["status"] == expected_status
        assert payload["name"] == "API transition response"
        assert payload["value_proposition"] == (
            "Return the persisted lifecycle state"
        )
        assert payload["outreach_angle"] == "Keep response projection fully loaded"
        assert payload["target_roles"] == [
            {
                "role": "CTO",
                "priority": 1,
                "reason": "Technical decision maker",
            }
        ]
        assert payload["hypotheses"] == [
            {
                "id": str(hypothesis_id),
                "statement": "A persisted transition regression hypothesis",
            }
        ]
        response_updated_at = datetime.fromisoformat(payload["updated_at"])
        assert response_updated_at.tzinfo is not None

        async with sessions() as observer:
            persisted = await observer.get(EngagementStrategy, strategy_id)
            assert persisted is not None
            assert persisted.status == expected_status
            assert persisted.updated_at == response_updated_at
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_session, None)
        else:
            app.dependency_overrides[get_session] = previous_override
        await engine.dispose()


@pytest.mark.asyncio
async def test_contact_discovery_rest_api_postgres_lifecycle_and_scoping(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    dispatch_entered = asyncio.Event()
    allow_dispatch_return = asyncio.Event()
    deliveries: list[tuple[str, str]] = []

    async def request_session_dependency():
        async with sessions() as session:
            yield session

    async def publish(workflow_type: str, discovery_run_id: str) -> None:
        assert workflow_type == WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value
        async with sessions() as observer:
            discovery = await observer.get(
                EngagementContactDiscoveryRun, UUID(discovery_run_id)
            )
            execution = await observer.scalar(
                select(WorkflowExecution).where(
                    WorkflowExecution.workflow_type == workflow_type,
                    WorkflowExecution.run_id == UUID(discovery_run_id),
                )
            )
            assert discovery is not None and discovery.status == "QUEUED"
            assert execution is not None and execution.status == "QUEUED"
        deliveries.append((workflow_type, discovery_run_id))
        dispatch_entered.set()
        await allow_dispatch_return.wait()

    app.dependency_overrides[get_session] = request_session_dependency
    monkeypatch.setattr(execute_workflow, "kiq", publish)
    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            async with session.begin():
                hypothesis = ExplorationHypothesis(
                    exploration_company_id=observation_id,
                    statement="A supported Contact Discovery opportunity",
                )
                session.add(hypothesis)
                await session.flush()
                hypothesis_id = hypothesis.id
            engagement = await EngagementService(session).create_campaign(
                EngagementCreate(
                    name="Contact Discovery API",
                    exploration_id=exploration_id,
                )
            )
            campaign_id = engagement.id
            started = await EngagementService(session).create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
                )
            )
            engagement_run_id = started.run.id
            strategies = await EngagementService(session).save_proposed_strategies(
                started.targets[0].id,
                [
                    StrategyInput(
                        name=f"Technical outreach {index}",
                        value_proposition="A relevant benefit",
                        outreach_angle="Discuss the technical plan",
                        target_roles=(
                            [
                                {
                                    "role": "CTO",
                                    "priority": 1,
                                    "reason": "Technical ownership",
                                }
                            ]
                            if index in {0, 1, 3}
                            else []
                        ),
                        hypothesis_ids=[hypothesis_id],
                    )
                    for index in range(4)
                ],
            )
            (
                strategy_id,
                discarded_strategy_id,
                roleless_strategy_id,
                proposed_strategy_id,
            ) = (item.id for item in strategies)
            await EngagementService(session).approve_strategy(
                campaign_id, engagement_run_id, strategy_id
            )
            await EngagementService(session).discard_strategy(
                campaign_id, engagement_run_id, discarded_strategy_id
            )
            await EngagementService(session).approve_strategy(
                campaign_id, engagement_run_id, roleless_strategy_id
            )

            # Reproduce the original shared-session failure: a scoped ownership
            # read autobegins the request session before the service begins its
            # own transaction. The corrected route performs the scoped lookup
            # inside the Contact service's transaction.
            await EngagementService(session).get_strategy(
                campaign_id, engagement_run_id, strategy_id
            )
            with pytest.raises(
                InvalidRequestError, match="transaction is already begun"
            ):
                await EngagementContactService(session).create_discovery_run(
                    ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id),
                    engagement_id=campaign_id,
                    engagement_run_id=engagement_run_id,
                )
            await session.rollback()

        base = (
            f"/api/v1/engagements/{campaign_id}/runs/{engagement_run_id}"
            f"/strategies/{strategy_id}/contact-discovery-runs"
        )
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            discarded_path = (
                f"/api/v1/engagements/{campaign_id}/runs/{engagement_run_id}"
                f"/strategies/{discarded_strategy_id}/contact-discovery-runs"
            )
            assert (await client.post(discarded_path)).status_code == 409
            proposed_path = (
                f"/api/v1/engagements/{campaign_id}/runs/{engagement_run_id}"
                f"/strategies/{proposed_strategy_id}/contact-discovery-runs"
            )
            assert (await client.post(proposed_path)).status_code == 409
            roleless_path = (
                f"/api/v1/engagements/{campaign_id}/runs/{engagement_run_id}"
                f"/strategies/{roleless_strategy_id}/contact-discovery-runs"
            )
            role_error = await client.post(roleless_path)
            assert role_error.status_code == 422
            assert role_error.json()["detail"]["code"] == (
                "CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED"
            )
            async with sessions() as session, session.begin():
                observation = await session.get(ExplorationCompany, observation_id)
                assert observation is not None
                company = await session.get(ResearchCompany, observation.company_id)
                assert company is not None
                company.name = "   "
            invalid_context = await client.post(base)
            assert invalid_context.status_code == 422
            async with sessions() as session, session.begin():
                company = await session.get(ResearchCompany, observation.company_id)
                assert company is not None
                company.name = "Original"
            created = await client.post(base)
            assert created.status_code == 201
            discovery_run_id = UUID(created.json()["id"])
            assert created.json()["status"] == "QUEUED"
            assert created.json()["workflow_execution_id"] is None
            assert deliveries == []
            unscheduled_detail = await client.get(f"{base}/{discovery_run_id}")
            assert unscheduled_detail.status_code == 200
            assert unscheduled_detail.json()["workflow_execution_id"] is None

            first_execute = asyncio.create_task(
                client.post(f"{base}/{discovery_run_id}/execute")
            )
            await asyncio.wait_for(dispatch_entered.wait(), timeout=5)
            duplicate = await client.post(f"{base}/{discovery_run_id}/execute")
            assert duplicate.status_code == 409
            allow_dispatch_return.set()
            scheduled = await first_execute
            assert scheduled.status_code == 202
            execution_id = UUID(scheduled.json()["workflow_execution_id"])
            assert scheduled.json()["id"] == str(discovery_run_id)
            assert scheduled.json()["engagement_strategy_id"] == str(strategy_id)
            assert scheduled.json()["status"] == "QUEUED"
            assert scheduled.json()["workflow_execution_id"] == str(execution_id)
            assert scheduled.headers["location"] == f"{base}/{discovery_run_id}"
            assert len(deliveries) == 1
            scheduled_detail = await client.get(f"{base}/{discovery_run_id}")
            assert scheduled_detail.status_code == 200
            assert scheduled_detail.json()["workflow_execution_id"] == str(
                execution_id
            )
            scheduled_history = await client.get(base)
            assert scheduled_history.status_code == 200
            scheduled_item = next(
                item
                for item in scheduled_history.json()["items"]
                if item["id"] == str(discovery_run_id)
            )
            assert "workflow_execution_id" not in scheduled_item
            async with sessions() as observer:
                execution = await observer.get(WorkflowExecution, execution_id)
                discovery = await observer.get(
                    EngagementContactDiscoveryRun, discovery_run_id
                )
                assert execution is not None and discovery is not None
                assert execution.status == discovery.status == "QUEUED"
                assert scheduled.json()["created_at"].replace("Z", "+00:00") == (
                    discovery.created_at.isoformat()
                )
                assert scheduled.json()["updated_at"].replace("Z", "+00:00") == (
                    discovery.updated_at.isoformat()
                )

            claim = await claim_workflow_run(
                sessions, WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY, discovery_run_id
            )
            assert claim.execution_id == execution_id
            running_detail = await client.get(f"{base}/{discovery_run_id}")
            assert running_detail.status_code == 200
            assert running_detail.json()["workflow_execution_id"] == str(
                execution_id
            )
            assert await transition_workflow_run(
                sessions,
                WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY,
                discovery_run_id,
                execution_id,
                "COMPLETED",
            )
            run_detail = await client.get(f"{base}/{discovery_run_id}")
            assert run_detail.status_code == 200
            assert run_detail.json()["status"] == "COMPLETED"
            assert run_detail.json()["workflow_execution_id"] == str(execution_id)
            assert run_detail.json()["started_at"] is not None
            assert run_detail.json()["completed_at"] is not None
            assert (
                await client.get(f"{base}/{discovery_run_id}/contacts")
            ).json() == []

            wrong_campaign = await client.get(
                f"/api/v1/engagements/{uuid4()}/runs/{engagement_run_id}"
                f"/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}"
            )
            assert wrong_campaign.status_code == 404

            repeated = await client.post(base)
            assert repeated.status_code == 201
            failed_run_id = UUID(repeated.json()["id"])
            queued_again = await client.post(f"{base}/{failed_run_id}/execute")
            assert queued_again.status_code == 202
            failed_execution_id = UUID(queued_again.json()["workflow_execution_id"])
            claim_failed = await claim_workflow_run(
                sessions, WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY, failed_run_id
            )
            assert claim_failed.execution_id == failed_execution_id
            async with sessions() as session:
                await EngagementContactService(session).create_contacts(
                    failed_run_id,
                    [
                        ContactCreate(
                            full_name="Alex Chen",
                            job_title="CTO",
                            company_name="Example",
                            email="alex@example.test",
                            source_urls=[
                                {
                                    "url": "https://example.test/team",
                                    "description": "Current CTO listing",
                                }
                            ],
                            verification_status="PARTIALLY_VERIFIED",
                        )
                    ],
                )
            assert await transition_workflow_run(
                sessions,
                WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY,
                failed_run_id,
                failed_execution_id,
                "FAILED",
            )
            failed_detail = await client.get(f"{base}/{failed_run_id}")
            assert failed_detail.json()["status"] == "FAILED"
            saved = await client.get(f"{base}/{failed_run_id}/contacts")
            assert saved.status_code == 200
            assert saved.json()[0]["full_name"] == "Alex Chen"
            assert (
                saved.json()[0]["source_urls"][0]["description"]
                == "Current CTO listing"
            )
            assert (
                await client.get(f"{base}/{discovery_run_id}/contacts")
            ).json() == []
            history = await client.get(base)
            assert history.status_code == 200
            assert [item["id"] for item in history.json()["items"]] == [
                str(failed_run_id),
                str(discovery_run_id),
            ]
            assert history.json()["items"][0]["contact_count"] == 1
            assert history.json()["total"] == 2
    finally:
        allow_dispatch_return.set()
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_outreach_draft_nested_mutations_use_service_transactions_postgres(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise draft routes with production service dependencies and one request session."""
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    request_session_ids: list[int] = []
    provider = AsyncMock()
    provider.generate_structured.return_value = {
        "subject": None,
        "body": "Following up about the integration.",
    }
    monkeypatch.setattr(
        "virtual_company.api.dependencies.create_configured_engagement_outreach_generation_service",
        lambda session: EngagementOutreachGenerationService(session, provider),
    )

    async def request_session_dependency():
        async with sessions() as session:
            request_session_ids.append(id(session))
            yield session

    app.dependency_overrides[get_session] = request_session_dependency
    try:
        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            campaign = await EngagementService(session).create_campaign(
                EngagementCreate(
                    name="Draft API transaction", exploration_id=exploration_id
                )
            )
            hypothesis_id = await hypothesis_for(session, observation_id)
            started = await EngagementService(session).create_run(
                EngagementRunCreate(
                    engagement_id=campaign.id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
                )
            )
            (strategy,) = await EngagementService(session).save_proposed_strategies(
                started.targets[0].id,
                [
                    StrategyInput(
                        name="Draft test strategy",
                        value_proposition="A useful benefit",
                        outreach_angle="Discuss the benefit",
                        target_roles=[
                            {"role": "CTO", "priority": 1, "reason": "Technical owner"}
                        ],
                    )
                ],
            )
            await EngagementService(session).approve_strategy(
                campaign.id, started.run.id, strategy.id
            )
            contacts = EngagementContactService(session)
            discovery = await contacts.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=strategy.id),
                engagement_id=campaign.id,
                engagement_run_id=started.run.id,
            )
            contact = await contacts.create_contact(
                discovery.id,
                ContactCreate(full_name="Alex Smith", verification_status="VERIFIED"),
            )
            draft = await persist_test_draft(
                session,
                contact.id,
                OutreachDraftCreate(
                    message_type="INITIAL",
                    channel="EMAIL",
                    subject="Original subject",
                    body="Original body",
                ),
            )
            rollback_draft = await persist_test_draft(
                session,
                contact.id,
                OutreachDraftCreate(
                    message_type="INITIAL",
                    channel="EMAIL",
                    subject="Rollback subject",
                    body="Rollback body",
                ),
            )
            linkedin_initial_draft = await persist_test_draft(
                session,
                contact.id,
                OutreachDraftCreate(
                    message_type="INITIAL",
                    channel="LINKEDIN",
                    subject=None,
                    body="Original LinkedIn body",
                ),
            )
            campaign_id, engagement_run_id = campaign.id, started.run.id
            strategy_id, discovery_run_id = strategy.id, discovery.id
            draft_id, rollback_draft_id = draft.id, rollback_draft.id
            async with session.begin():
                discovery.status = "COMPLETED"

        base = (
            f"/api/v1/engagements/{campaign_id}/runs/{engagement_run_id}"
            f"/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}"
            "/outreach-drafts"
        )
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            generated = await client.post(
                f"{base}/generate",
                json={
                    "contact_ids": [str(contact.id)],
                    "channel": "LINKEDIN",
                    "message_type": "FOLLOW_UP",
                },
            )
            assert generated.status_code == 200, generated.text
            generated_draft = generated.json()["drafts"][0]
            assert generated.json()["successful_count"] == 1
            assert "reason" not in generated_draft
            assert generated_draft["contact_id"] == str(contact.id)
            assert generated_draft["channel"] == "LINKEDIN"
            assert generated_draft["message_type"] == "FOLLOW_UP"
            assert generated_draft["subject"] is None
            history = await client.get(base, params={"limit": 1, "offset": 0})
            assert history.status_code == 200
            assert history.json() == {
                "items": [generated_draft], "total": 4, "limit": 1, "offset": 0
            }
            generated_id = generated_draft["id"]
            reopened = await client.get(f"{base}/{generated_id}")
            assert reopened.status_code == 200
            assert reopened.json() == generated_draft
            for invalid_path in (
                (
                    f"/api/v1/engagements/{uuid4()}/runs/{engagement_run_id}"
                    f"/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}"
                    f"/outreach-drafts/{draft_id}"
                ),
                (
                    f"/api/v1/engagements/{campaign_id}/runs/{uuid4()}"
                    f"/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}"
                    f"/outreach-drafts/{draft_id}"
                ),
                (
                    f"/api/v1/engagements/{campaign_id}/runs/{engagement_run_id}"
                    f"/strategies/{uuid4()}/contact-discovery-runs/{discovery_run_id}"
                    f"/outreach-drafts/{draft_id}"
                ),
                base.replace(
                    f"/contact-discovery-runs/{discovery_run_id}/",
                    f"/contact-discovery-runs/{uuid4()}/",
                )
                + f"/{draft_id}",
            ):
                before = len(request_session_ids)
                assert (await client.get(invalid_path)).status_code == 404
                assert len(request_session_ids) == before + 1

            invalid_edit = await client.patch(
                f"{base}/{draft_id}", json={"subject": None}
            )
            assert invalid_edit.status_code == 422
            async with sessions() as observer:
                persisted = await observer.get(EngagementOutreachDraft, draft_id)
                assert persisted is not None
                assert (persisted.subject, persisted.body) == (
                    "Original subject",
                    "Original body",
                )

            original_update = EngagementContactRepository.update_draft

            async def update_then_fail(repository, persisted, data):
                await original_update(repository, persisted, data)
                raise RuntimeError("Injected draft update failure")

            monkeypatch.setattr(
                EngagementContactRepository, "update_draft", update_then_fail
            )
            failed_update = await client.patch(
                f"{base}/{draft_id}", json={"body": "Must roll back"}
            )
            assert failed_update.status_code == 500
            monkeypatch.setattr(
                EngagementContactRepository, "update_draft", original_update
            )
            async with sessions() as observer:
                persisted = await observer.get(EngagementOutreachDraft, draft_id)
                assert persisted is not None and persisted.body == "Original body"

            updated = await client.patch(
                f"{base}/{draft_id}", json={"body": "Saved through service"}
            )
            assert updated.status_code == 200
            assert updated.json()["body"] == "Saved through service"
            assert "reason" not in updated.json()

            original_delete = EngagementContactRepository.delete_draft

            async def delete_then_fail(repository, persisted):
                await original_delete(repository, persisted)
                raise RuntimeError("Injected draft deletion failure")

            monkeypatch.setattr(
                EngagementContactRepository, "delete_draft", delete_then_fail
            )
            failed_delete = await client.delete(f"{base}/{rollback_draft_id}")
            assert failed_delete.status_code == 500
            monkeypatch.setattr(
                EngagementContactRepository, "delete_draft", original_delete
            )
            async with sessions() as observer:
                assert await observer.get(EngagementOutreachDraft, rollback_draft_id)
                assert await observer.get(
                    EngagementOutreachDraft, linkedin_initial_draft.id
                )

            deleted = await client.delete(f"{base}/{draft_id}")
            assert deleted.status_code == 204
            assert (await client.delete(f"{base}/{draft_id}")).status_code == 404
            assert (await client.get(f"{base}/{generated_id}")).status_code == 200
            provider.generate_structured.assert_awaited_once()
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_empty_outreach_draft_history_returns_200_before_discovery_postgres(
    migrated_database_url: str,
) -> None:
    """Fresh migration and real API return an empty Draft page for a queued Run."""
    engine = create_async_engine(migrated_database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def request_session_dependency():
        async with sessions() as session:
            yield session

    previous_override = app.dependency_overrides.get(get_session)
    app.dependency_overrides[get_session] = request_session_dependency
    try:
        async with engine.connect() as connection:
            columns = await connection.run_sync(
                lambda sync_connection: {
                    column["name"]
                    for column in inspect(sync_connection).get_columns(
                        "engagement_outreach_draft"
                    )
                }
            )
        assert "reason" not in columns
        assert {
            "engagement_contact_id",
            "message_type",
            "channel",
            "subject",
            "body",
            "created_at",
            "updated_at",
        } <= columns

        async with sessions() as session:
            (exploration_id, observation_id), _ = await create_observations(session)
            hypothesis_id = await hypothesis_for(session, observation_id)
            engagement = await EngagementService(session).create_campaign(
                EngagementCreate(
                    name="Empty Outreach Draft history API",
                    exploration_id=exploration_id,
                )
            )
            started = await EngagementService(session).create_run(
                EngagementRunCreate(
                    engagement_id=engagement.id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
                )
            )
            (strategy,) = await EngagementService(session).save_proposed_strategies(
                started.targets[0].id,
                [
                    StrategyInput(
                        name="Empty history test",
                        value_proposition="Preserve a working draft history",
                        outreach_angle="Validate the draft retrieval contract",
                        target_roles=[
                            {
                                "role": "CTO",
                                "priority": 1,
                                "reason": "Owns technical decisions",
                            }
                        ],
                    )
                ],
            )
            await EngagementService(session).approve_strategy(
                engagement.id, started.run.id, strategy.id
            )
            discovery = await EngagementContactService(session).create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=strategy.id),
                engagement_id=engagement.id,
                engagement_run_id=started.run.id,
            )
            assert discovery.status == "QUEUED"
            path = (
                f"/api/v1/engagements/{engagement.id}/runs/{started.run.id}"
                f"/strategies/{strategy.id}/contact-discovery-runs/{discovery.id}"
                "/outreach-drafts"
            )

        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            response = await client.get(path, params={"limit": 25, "offset": 0})

        assert response.status_code == 200, response.text
        assert response.json() == {
            "items": [],
            "total": 0,
            "limit": 25,
            "offset": 0,
        }
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_session, None)
        else:
            app.dependency_overrides[get_session] = previous_override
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
            campaign = await service.create_campaign(
                EngagementCreate(
                    name="Strategy deletion race", exploration_id=exploration_id
                )
            )
            campaign_id = campaign.id
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [
                                await hypothesis_for(session, observation_id)
                            ],
                        }
                    ],
                )
            )
            (strategy,) = await service.save_proposed_strategies(
                started.targets[0].id,
                [
                    StrategyInput(
                        name="Concurrency",
                        value_proposition="Benefit",
                        outreach_angle="Angle",
                        target_roles=[
                            {
                                "role": "CTO",
                                "priority": 1,
                                "reason": "Technical decisions",
                            }
                        ],
                    )
                ],
            )
            run_id, strategy_id = started.run.id, strategy.id
            approved = await service.approve_strategy(campaign_id, run_id, strategy_id)
            assert approved is not None

        ready = asyncio.Event()

        async def create_discovery():
            async with AsyncSession(engine, expire_on_commit=False) as session:
                await ready.wait()
                return await EngagementContactService(session).create_discovery_run(
                    ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id),
                    engagement_id=campaign_id,
                    engagement_run_id=run_id,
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
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(EngagementContactDiscoveryRun)
                        .where(
                            EngagementContactDiscoveryRun.engagement_strategy_id
                            == strategy_id
                        )
                    )
                    == 1
                )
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
                campaign = await engagement_service.create_campaign(
                    EngagementCreate(
                        name="Generation test", exploration_id=exploration_id
                    )
                )
                campaign_id = campaign.id
                started = await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[
                            {
                                "exploration_company_id": observation_id,
                                "hypothesis_ids": [hypothesis_id],
                            }
                        ],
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
                    assert (
                        await session.scalar(
                            select(
                                EngagementStrategyHypothesis.exploration_hypothesis_id
                            ).where(
                                EngagementStrategyHypothesis.engagement_strategy_id
                                == strategy_id
                            )
                        )
                        == hypothesis_id
                    )
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(EngagementStrategy)
                            .where(EngagementStrategy.engagement_target_id == target_id)
                        )
                        == 1
                    )
                    persisted_strategy = await session.get(
                        EngagementStrategy, strategy_id
                    )
                    assert persisted_strategy is not None
                    assert persisted_strategy.name == "Integration opportunity"
                    assert persisted_strategy.status == "PROPOSED"
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(WorkflowExecution)
                            .where(WorkflowExecution.run_id == run_id)
                        )
                        == 0
                    )
                    run = await session.get(EngagementRun, run_id)
                    target = await session.get(EngagementTarget, target_id)
                    assert run is not None and run.status == "QUEUED"
                    assert target is not None and target.status == "QUEUED"

                second_run = await engagement_service.create_run(
                    EngagementRunCreate(
                        engagement_id=campaign_id,
                        targets=[
                            {
                                "exploration_company_id": observation_id,
                                "hypothesis_ids": [hypothesis_id],
                            }
                        ],
                        max_strategies=1,
                    )
                )
                failing_target_id = second_run.targets[0].id
                failing_generation = EngagementStrategyGenerationService(
                    session, ProviderStub()
                )
                create_proposed = (
                    failing_generation._engagement._strategies.create_proposed
                )

                async def fail_after_insert(target_id, inputs):
                    await create_proposed(target_id, inputs)
                    raise RuntimeError("Injected Strategy persistence failure")

                monkeypatch.setattr(
                    failing_generation._engagement._strategies,
                    "create_proposed",
                    fail_after_insert,
                )
                with pytest.raises(
                    RuntimeError, match="Injected Strategy persistence failure"
                ):
                    await failing_generation.generate_for_target(failing_target_id)
                async with session.begin():
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(EngagementStrategy)
                            .where(
                                EngagementStrategy.engagement_target_id
                                == failing_target_id
                            )
                        )
                        == 0
                    )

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
            campaign = await engagement_service.create_campaign(
                EngagementCreate(
                    name="Concurrent generation", exploration_id=exploration_id
                )
            )
            started = await engagement_service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign.id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [hypothesis_id],
                        }
                    ],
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
            assert (
                await verify.scalar(
                    select(func.count())
                    .select_from(EngagementStrategy)
                    .where(EngagementStrategy.engagement_target_id == target_id)
                )
                == 1
            )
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
            (
                (old_source_id, old_observation_id),
                (new_source_id, new_observation_id),
            ) = await create_observations(first)

            service = EngagementService(first)
            other = EngagementService(second)
            engagement = await service.create_campaign(
                EngagementCreate(
                    name="Cross-session campaign", exploration_id=old_source_id
                )
            )
            engagement_id = engagement.id
            moved = await other.update_campaign(
                engagement_id, EngagementUpdate(exploration_id=new_source_id)
            )
            assert moved is not None and moved.exploration_id == new_source_id
            assert engagement.exploration_id == old_source_id
            with pytest.raises(EngagementOwnershipError):
                await service.create_run(
                    EngagementRunCreate(
                        engagement_id=engagement_id,
                        targets=[
                            {
                                "exploration_company_id": old_observation_id,
                                "hypothesis_ids": [
                                    await hypothesis_for(first, old_observation_id)
                                ],
                            }
                        ],
                    )
                )
            started = await service.create_run(
                EngagementRunCreate(
                    engagement_id=engagement_id,
                    targets=[
                        {
                            "exploration_company_id": new_observation_id,
                            "hypothesis_ids": [
                                await hypothesis_for(first, new_observation_id)
                            ],
                        }
                    ],
                )
            )
            target_id, run_id = started.targets[0].id, started.run.id
            proposal = StrategyInput(
                name="Proposal",
                value_proposition="Benefit",
                outreach_angle="Angle",
                target_roles=[
                    {"role": "CTO", "priority": 1, "reason": "Technical decisions"}
                ],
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
                cached_selection = await other.list_strategies(
                    engagement_id, run_id, target_id
                )
                assert cached_selection and cached_selection[0].status == "PROPOSED"
            (approved,) = await service.finalize_strategy_selection(
                target_id, [strategy_id]
            )
            assert approved.status == "APPROVED"
            with pytest.raises(EngagementConflictError, match="already exist"):
                await competing.save_proposed_strategies(target_id, [proposal])
            with pytest.raises(EngagementConflictError, match="already been finalized"):
                await other.finalize_strategy_selection(target_id, [])
            async with third.begin():
                persisted = await competing.list_strategies(
                    engagement_id, run_id, target_id
                )
            assert persisted and [(item.id, item.status) for item in persisted] == [
                (strategy_id, "APPROVED")
            ]

            contacts = EngagementContactService(first)
            discovery = await contacts.create_discovery_run(
                ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id),
                engagement_id=engagement_id,
                engagement_run_id=run_id,
            )
            contact = await contacts.create_contact(
                discovery.id,
                ContactCreate(full_name="Example", verification_status="UNVERIFIED"),
            )
            draft = await persist_test_draft(
                first,
                contact.id,
                OutreachDraftCreate(
                    message_type="INITIAL",
                    channel="EMAIL",
                    subject="Original subject",
                    body="Original",
                ),
            )
            edited = await EngagementContactService(second).update_nested_draft(
                engagement_id,
                run_id,
                strategy_id,
                discovery.id,
                draft.id,
                OutreachDraftUpdate(body="Replacement"),
            )
            assert edited is not None and edited.body == "Replacement"
            assert draft.body == "Original"
            restored = await contacts.update_nested_draft(
                engagement_id,
                run_id,
                strategy_id,
                discovery.id,
                draft.id,
                OutreachDraftUpdate(body="Original"),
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
            campaign = await service.create_campaign(
                EngagementCreate(name="Reparent", exploration_id=source_a)
            )
            campaign_id = campaign.id
            assert not hasattr(Engagement, "sealed_at")
            assert "sealed_at" not in Engagement.__table__.c
            moved = await other.update_campaign(
                campaign_id, EngagementUpdate(exploration_id=source_b)
            )
            assert moved and moved.exploration_id == source_b
            run_data = EngagementRunCreate(
                engagement_id=campaign_id,
                targets=[
                    {
                        "exploration_company_id": observation_id,
                        "hypothesis_ids": [await hypothesis_for(first, observation_id)],
                    }
                ],
            )

            async def fail_after_insert(
                target_id: UUID, hypothesis_ids: list[UUID]
            ) -> None:
                raise RuntimeError("Injected first Run failure")

            with monkeypatch.context() as patches:
                patches.setattr(
                    service._runs, "create_target_hypotheses", fail_after_insert
                )
                with pytest.raises(RuntimeError, match="Injected first Run failure"):
                    await service.create_run(run_data)
            async with observer.begin():
                assert (await EngagementService(observer).list_run_summaries(campaign_id, 100, 0)).items == []

            ready, release = asyncio.Event(), asyncio.Event()
            update_pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()
            create_links = service._runs.create_target_hypotheses
            lock_campaign = other._engagements.get_by_id_for_update

            async def pause_run(target_id: UUID, hypothesis_ids: list[UUID]) -> None:
                await create_links(target_id, hypothesis_ids)
                ready.set()
                await release.wait()

            async def capture_lock(engagement_id: UUID) -> Engagement | None:
                update_pid.set_result(
                    await second.scalar(select(func.pg_backend_pid()))
                )
                return await lock_campaign(engagement_id)

            async def expect_conflict() -> None:
                with pytest.raises(EngagementConflictError, match="Runs exist"):
                    await other.update_campaign(
                        campaign_id, EngagementUpdate(exploration_id=source_a)
                    )

            with monkeypatch.context() as patches:
                patches.setattr(service._runs, "create_target_hypotheses", pause_run)
                patches.setattr(
                    other._engagements, "get_by_id_for_update", capture_lock
                )
                async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
                    run_task = tasks.create_task(service.create_run(run_data))
                    await ready.wait()
                    tasks.create_task(expect_conflict())
                    pid = await update_pid
                    async with observer.begin():
                        while not await observer.scalar(
                            select(func.pg_blocking_pids(pid))
                        ):
                            await asyncio.sleep(0.01)
                    release.set()
            first_run = run_task.result().run
            assert first_run.max_strategies == 7

            second_run = await service.create_run(run_data)
            with pytest.raises(EngagementConflictError, match="Runs exist"):
                await other.update_campaign(
                    campaign_id, EngagementUpdate(exploration_id=source_a)
                )
            noop = await other.update_campaign(
                campaign_id, EngagementUpdate(exploration_id=source_b, name="Renamed")
            )
            assert noop and noop.name == "Renamed"
            explicit = await service.create_run(
                EngagementRunCreate(
                    engagement_id=campaign_id,
                    targets=[
                        {
                            "exploration_company_id": observation_id,
                            "hypothesis_ids": [
                                await hypothesis_for(first, observation_id)
                            ],
                        }
                    ],
                    max_strategies=3,
                )
            )
            assert explicit.run.max_strategies == 3
            default_run = await EngagementService(second, settings=defaults).create_run(
                run_data
            )
            assert default_run.run.max_strategies == 5
            for run_id in (
                first_run.id,
                second_run.run.id,
                explicit.run.id,
                default_run.run.id,
            ):
                assert await service.delete_run(campaign_id, run_id)
                if run_id == first_run.id:
                    with pytest.raises(EngagementConflictError, match="Runs exist"):
                        await other.update_campaign(
                            campaign_id, EngagementUpdate(exploration_id=source_a)
                        )
            reparented = await other.update_campaign(
                campaign_id,
                EngagementUpdate(exploration_id=source_a, description="Updated"),
            )
            assert reparented and reparented.exploration_id == source_a
            assert reparented.description == "Updated"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_exploration_deletion_conflicts_with_a_completed_source_run(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            (eligible_source, _), _ = await create_observations(session)
            exploration_id = eligible_source
            engagements = EngagementService(session)
            await engagements.create_campaign(
                EngagementCreate(
                    name="References source", exploration_id=exploration_id
                )
            )
            explorations = ExplorationService(
                session, MagicMock(spec=ObligationGenerator)
            )
            with pytest.raises(
                ExplorationLifecycleConflictError, match="already been run"
            ):
                await explorations.delete(exploration_id)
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
