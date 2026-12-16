"""Persistence operations for Engagement Runs and their selected targets."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from virtual_company.db.models import (
    Engagement,
    EngagementContactDiscoveryRun,
    EngagementRun,
    EngagementStrategy,
    EngagementTarget,
    EngagementTargetHypothesis,
    ExplorationCompany,
    ExplorationFact,
    ExplorationHypothesis,
    ExplorationRun,
    WorkflowExecution,
)
from virtual_company.domain.engagement.contracts import (
    EngagementRunStatus,
    EngagementTargetStatus,
)
from virtual_company.domain.exploration.run import ExplorationRunStatus
from virtual_company.repositories.workflow_execution import WorkflowExecutionStatus
from virtual_company.task_queue.workflow_types import WorkflowType


class EngagementRunRepository:
    """Persist run and target rows and look up source provenance."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self, engagement_id: UUID, *, max_strategies: int
    ) -> EngagementRun:
        run = EngagementRun(
            engagement_id=engagement_id,
            max_strategies=max_strategies,
            status=EngagementRunStatus.QUEUED.value,
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def create_target(
        self, run: EngagementRun, observation_id: UUID
    ) -> EngagementTarget:
        target = EngagementTarget(
            engagement_run_id=run.id,
            exploration_company_id=observation_id,
            status=EngagementTargetStatus.QUEUED.value,
        )
        self._session.add(target)
        await self._session.flush()
        return target

    async def create_target_hypotheses(
        self, target_id: UUID, hypothesis_ids: list[UUID]
    ) -> None:
        self._session.add_all(
            [
                EngagementTargetHypothesis(
                    engagement_target_id=target_id,
                    exploration_hypothesis_id=hypothesis_id,
                )
                for hypothesis_id in hypothesis_ids
            ]
        )
        await self._session.flush()

    async def get_by_id(self, run_id: UUID) -> EngagementRun | None:
        return await self._session.get(EngagementRun, run_id)

    async def get_by_id_for_update(self, run_id: UUID) -> EngagementRun | None:
        statement = (
            select(EngagementRun).where(EngagementRun.id == run_id).with_for_update()
        )
        return await self._session.scalar(statement)

    async def get_by_id_for_engagement(
        self, run_id: UUID, engagement_id: UUID
    ) -> EngagementRun | None:
        statement = select(EngagementRun).where(
            EngagementRun.id == run_id,
            EngagementRun.engagement_id == engagement_id,
        )
        return await self._session.scalar(statement)

    async def list_summary_page(
        self, engagement_id: UUID, limit: int, offset: int
    ) -> tuple[list[tuple[EngagementRun, int, int]], int]:
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(EngagementRun)
                .where(EngagementRun.engagement_id == engagement_id)
            )
            or 0
        )
        run_page = (
            select(EngagementRun.id)
            .where(EngagementRun.engagement_id == engagement_id)
            .order_by(EngagementRun.created_at.desc(), EngagementRun.id.desc())
            .limit(limit)
            .offset(offset)
            .subquery()
        )
        target_hypotheses = (
            select(
                EngagementTarget.engagement_run_id.label("run_id"),
                func.count(EngagementTargetHypothesis.exploration_hypothesis_id).label(
                    "count"
                ),
            )
            .join(
                EngagementTargetHypothesis,
                EngagementTargetHypothesis.engagement_target_id == EngagementTarget.id,
            )
            .join(run_page, run_page.c.id == EngagementTarget.engagement_run_id)
            .group_by(EngagementTarget.engagement_run_id)
            .subquery()
        )
        strategy_counts = (
            select(
                EngagementTarget.engagement_run_id.label("run_id"),
                func.count(EngagementStrategy.id).label("count"),
            )
            .join(
                EngagementStrategy,
                EngagementStrategy.engagement_target_id == EngagementTarget.id,
            )
            .join(run_page, run_page.c.id == EngagementTarget.engagement_run_id)
            .group_by(EngagementTarget.engagement_run_id)
            .subquery()
        )
        statement = (
            select(
                EngagementRun,
                func.coalesce(target_hypotheses.c.count, 0),
                func.coalesce(strategy_counts.c.count, 0),
            )
            .outerjoin(
                target_hypotheses, target_hypotheses.c.run_id == EngagementRun.id
            )
            .outerjoin(strategy_counts, strategy_counts.c.run_id == EngagementRun.id)
            .join(run_page, run_page.c.id == EngagementRun.id)
            .options(
                selectinload(EngagementRun.engagement).selectinload(
                    Engagement.exploration
                ),
                selectinload(EngagementRun.targets)
                .selectinload(EngagementTarget.exploration_company)
                .selectinload(ExplorationCompany.company),
                selectinload(EngagementRun.targets)
                .selectinload(EngagementTarget.exploration_company)
                .selectinload(ExplorationCompany.run),
            )
            .order_by(EngagementRun.created_at.desc(), EngagementRun.id.desc())
        )
        rows = (await self._session.execute(statement)).all()
        return rows, total

    async def get_detail(
        self, run_id: UUID, engagement_id: UUID
    ) -> tuple[EngagementRun, int] | None:
        statement = (
            select(EngagementRun)
            .where(
                EngagementRun.id == run_id, EngagementRun.engagement_id == engagement_id
            )
            .options(
                selectinload(EngagementRun.engagement).selectinload(
                    Engagement.exploration
                ),
                selectinload(EngagementRun.targets)
                .selectinload(EngagementTarget.exploration_company)
                .selectinload(ExplorationCompany.company),
                selectinload(EngagementRun.targets)
                .selectinload(EngagementTarget.exploration_company)
                .selectinload(ExplorationCompany.run),
                selectinload(EngagementRun.targets)
                .selectinload(EngagementTarget.hypothesis_associations)
                .selectinload(EngagementTargetHypothesis.exploration_hypothesis),
            )
        )
        run = await self._session.scalar(statement)
        if run is None:
            return None
        from virtual_company.db.models import EngagementStrategy

        strategy_count = int(
            await self._session.scalar(
                select(func.count())
                .select_from(EngagementStrategy)
                .join(
                    EngagementTarget,
                    EngagementTarget.id == EngagementStrategy.engagement_target_id,
                )
                .where(EngagementTarget.engagement_run_id == run_id)
            )
            or 0
        )
        return run, strategy_count

    async def exploration_id_for_observation(self, observation_id: UUID) -> UUID | None:
        statement = (
            select(ExplorationRun.exploration_id)
            .join(
                ExplorationCompany,
                ExplorationCompany.exploration_run_id == ExplorationRun.id,
            )
            .where(ExplorationCompany.id == observation_id)
        )
        return await self._session.scalar(statement)

    async def eligible_observation_for_engagement(
        self, observation_id: UUID, exploration_id: UUID
    ) -> bool:
        statement = select(
            exists(
                select(ExplorationHypothesis.id)
                .join(
                    ExplorationCompany,
                    ExplorationCompany.id
                    == ExplorationHypothesis.exploration_company_id,
                )
                .join(
                    ExplorationRun,
                    ExplorationRun.id == ExplorationCompany.exploration_run_id,
                )
                .where(
                    ExplorationCompany.id == observation_id,
                    ExplorationRun.exploration_id == exploration_id,
                    ExplorationRun.status == ExplorationRunStatus.COMPLETED.value,
                )
            )
        )
        return bool(await self._session.scalar(statement))

    async def hypothesis_ids_for_observation(
        self, observation_id: UUID, hypothesis_ids: list[UUID]
    ) -> set[UUID]:
        if not hypothesis_ids:
            return set()
        statement = select(ExplorationHypothesis.id).where(
            ExplorationHypothesis.exploration_company_id == observation_id,
            ExplorationHypothesis.id.in_(hypothesis_ids),
        )
        return set(await self._session.scalars(statement))

    async def get_target(self, target_id: UUID) -> EngagementTarget | None:
        return await self._session.get(EngagementTarget, target_id)

    async def get_target_for_run(
        self, target_id: UUID, run_id: UUID
    ) -> EngagementTarget | None:
        statement = select(EngagementTarget).where(
            EngagementTarget.id == target_id,
            EngagementTarget.engagement_run_id == run_id,
        )
        return await self._session.scalar(statement)

    async def get_strategy_generation_target(
        self, target_id: UUID
    ) -> EngagementTarget | None:
        """Load a Target with the persisted context needed for Strategy generation."""
        statement = (
            select(EngagementTarget)
            .where(EngagementTarget.id == target_id)
            .options(
                selectinload(EngagementTarget.engagement_run)
                .selectinload(EngagementRun.engagement)
                .selectinload(Engagement.exploration),
                selectinload(EngagementTarget.exploration_company).selectinload(
                    ExplorationCompany.company
                ),
                selectinload(EngagementTarget.hypothesis_associations)
                .selectinload(EngagementTargetHypothesis.exploration_hypothesis)
                .selectinload(ExplorationHypothesis.facts)
                .selectinload(ExplorationFact.evidence),
            )
        )
        return await self._session.scalar(statement)

    async def get_run_for_locked_target(self, target_id: UUID) -> EngagementRun | None:
        statement = (
            select(EngagementRun)
            .join(
                EngagementTarget, EngagementTarget.engagement_run_id == EngagementRun.id
            )
            .where(EngagementTarget.id == target_id)
            .with_for_update(of=EngagementTarget)
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(statement)

    async def list_targets(self, run_id: UUID) -> list[EngagementTarget]:
        statement = (
            select(EngagementTarget)
            .where(EngagementTarget.engagement_run_id == run_id)
            .order_by(EngagementTarget.created_at.asc(), EngagementTarget.id.asc())
        )
        return list(await self._session.scalars(statement))

    async def lock_targets(self, run_id: UUID) -> list[EngagementTarget]:
        statement = (
            select(EngagementTarget)
            .where(EngagementTarget.engagement_run_id == run_id)
            .with_for_update()
        )
        return list(await self._session.scalars(statement))

    async def selected_hypothesis_ids(self, target_id: UUID) -> set[UUID]:
        statement = select(EngagementTargetHypothesis.exploration_hypothesis_id).where(
            EngagementTargetHypothesis.engagement_target_id == target_id
        )
        return set(await self._session.scalars(statement))

    async def has_contact_discovery_runs(self, run_id: UUID) -> bool:
        statement = select(
            exists(
                select(1)
                .select_from(EngagementContactDiscoveryRun)
                .join(
                    EngagementStrategy,
                    EngagementStrategy.id
                    == EngagementContactDiscoveryRun.engagement_strategy_id,
                )
                .join(
                    EngagementTarget,
                    EngagementTarget.id == EngagementStrategy.engagement_target_id,
                )
                .where(EngagementTarget.engagement_run_id == run_id)
            )
        )
        return bool(await self._session.scalar(statement))

    async def has_active_execution(self, run_id: UUID) -> bool:
        statement = select(
            exists().where(
                WorkflowExecution.workflow_type == WorkflowType.ENGAGEMENT_STRATEGY.value,
                WorkflowExecution.run_id == run_id,
                WorkflowExecution.status.in_(
                    (
                        WorkflowExecutionStatus.QUEUED.value,
                        WorkflowExecutionStatus.RUNNING.value,
                    )
                ),
            )
        )
        return bool(await self._session.scalar(statement))

    async def delete_tree(self, run: EngagementRun) -> None:
        target_ids = select(EngagementTarget.id).where(
            EngagementTarget.engagement_run_id == run.id
        )
        await self._session.execute(
            delete(EngagementTargetHypothesis).where(
                EngagementTargetHypothesis.engagement_target_id.in_(target_ids)
            )
        )
        await self._session.execute(
            delete(EngagementTarget).where(EngagementTarget.id.in_(target_ids))
        )
        await self._session.delete(run)
        await self._session.flush()
