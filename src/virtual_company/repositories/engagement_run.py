"""Persistence operations for Engagement Runs and their selected targets."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, exists, select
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


class EngagementRunRepository:
    """Persist run and target rows and look up source provenance."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, engagement_id: UUID, *, max_strategies: int) -> EngagementRun:
        run = EngagementRun(
            engagement_id=engagement_id,
            max_strategies=max_strategies,
            status=EngagementRunStatus.QUEUED.value,
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def create_target(self, run: EngagementRun, observation_id: UUID) -> EngagementTarget:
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
            select(EngagementRun)
            .where(EngagementRun.id == run_id)
            .with_for_update()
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

    async def list_by_engagement_id(self, engagement_id: UUID) -> list[EngagementRun]:
        statement = (
            select(EngagementRun)
            .where(EngagementRun.engagement_id == engagement_id)
            .order_by(EngagementRun.created_at.desc(), EngagementRun.id.desc())
        )
        return list(await self._session.scalars(statement))

    async def exploration_id_for_observation(
        self, observation_id: UUID
    ) -> UUID | None:
        statement = (
            select(ExplorationRun.exploration_id)
            .join(
                ExplorationCompany,
                ExplorationCompany.exploration_run_id == ExplorationRun.id,
            )
            .where(ExplorationCompany.id == observation_id)
        )
        return await self._session.scalar(statement)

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
            .join(EngagementTarget, EngagementTarget.engagement_run_id == EngagementRun.id)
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
                WorkflowExecution.workflow_type == "engagement_strategy",
                WorkflowExecution.run_id == run_id,
                WorkflowExecution.status.in_(("QUEUED", "RUNNING")),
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
