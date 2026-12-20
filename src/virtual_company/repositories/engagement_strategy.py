"""Persistence operations for proposed Engagement Strategies."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, case, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from virtual_company.db.models import (
    Engagement,
    EngagementContactDiscoveryRun,
    EngagementRun,
    EngagementStrategy,
    EngagementStrategyHypothesis,
    EngagementTarget,
    ExplorationCompany,
    ExplorationFact,
    ExplorationHypothesis,
)
from virtual_company.domain.engagement.contracts import EngagementStrategyStatus
from virtual_company.domain.engagement.dtos import StrategyInput


class EngagementStrategyRepository:
    """Persist strategy content and approval status without committing."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_proposed(
        self, target_id: UUID, strategies: list[StrategyInput]
    ) -> list[EngagementStrategy]:
        created: list[EngagementStrategy] = []
        for data in strategies:
            strategy = EngagementStrategy(
                engagement_target_id=target_id,
                name=data.name,
                value_proposition=data.value_proposition,
                outreach_angle=data.outreach_angle,
                target_roles=[item.model_dump() for item in data.target_roles],
                reasoning=data.reasoning,
                status=EngagementStrategyStatus.PROPOSED.value,
            )
            strategy.hypothesis_associations = [
                EngagementStrategyHypothesis(
                    exploration_hypothesis_id=hypothesis_id,
                )
                for hypothesis_id in data.hypothesis_ids
            ]
            self._session.add(strategy)
            created.append(strategy)
        await self._session.flush()
        return created

    async def get_by_id(self, strategy_id: UUID) -> EngagementStrategy | None:
        return await self._session.get(EngagementStrategy, strategy_id)

    async def get_discovery_context(
        self, strategy_id: UUID
    ) -> EngagementStrategy | None:
        statement = (
            select(EngagementStrategy)
            .where(EngagementStrategy.id == strategy_id)
            .options(
                selectinload(EngagementStrategy.engagement_target)
                .selectinload(EngagementTarget.engagement_run)
                .selectinload(EngagementRun.engagement)
                .selectinload(Engagement.exploration),
                selectinload(EngagementStrategy.engagement_target)
                .selectinload(EngagementTarget.exploration_company)
                .selectinload(ExplorationCompany.company),
                selectinload(EngagementStrategy.engagement_target)
                .selectinload(EngagementTarget.exploration_company)
                .selectinload(ExplorationCompany.run),
                selectinload(EngagementStrategy.engagement_target).selectinload(
                    EngagementTarget.hypothesis_associations
                ),
                selectinload(EngagementStrategy.hypothesis_associations)
                .selectinload(EngagementStrategyHypothesis.exploration_hypothesis)
                .selectinload(ExplorationHypothesis.facts)
                .selectinload(ExplorationFact.evidence),
            )
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(statement)

    async def get_by_id_for_update(
        self, strategy_id: UUID
    ) -> EngagementStrategy | None:
        statement = (
            select(EngagementStrategy)
            .where(EngagementStrategy.id == strategy_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(statement)

    async def list_by_target(self, target_id: UUID) -> list[EngagementStrategy]:
        statement = (
            select(EngagementStrategy)
            .where(EngagementStrategy.engagement_target_id == target_id)
            .order_by(EngagementStrategy.created_at.asc(), EngagementStrategy.id.asc())
            .execution_options(populate_existing=True)
        )
        return list(await self._session.scalars(statement))

    async def list_by_run(self, run_id: UUID) -> list[EngagementStrategy]:
        statement = (
            select(EngagementStrategy)
            .join(EngagementTarget)
            .where(EngagementTarget.engagement_run_id == run_id)
            .options(
                selectinload(EngagementStrategy.hypothesis_associations).selectinload(
                    EngagementStrategyHypothesis.exploration_hypothesis
                )
            )
            .order_by(EngagementStrategy.created_at.asc(), EngagementStrategy.id.asc())
        )
        return list(await self._session.scalars(statement))

    async def get_by_id_for_run(
        self, strategy_id: UUID, run_id: UUID, engagement_id: UUID
    ) -> EngagementStrategy | None:
        statement = self._strategy_for_run_statement(strategy_id, run_id, engagement_id)
        return await self._session.scalar(statement)

    async def exists_for_run(
        self, strategy_id: UUID, run_id: UUID, engagement_id: UUID
    ) -> bool:
        statement = select(
            exists(
                select(1)
                .select_from(EngagementStrategy)
                .join(EngagementTarget)
                .join(EngagementRun)
                .where(
                    EngagementStrategy.id == strategy_id,
                    EngagementTarget.engagement_run_id == run_id,
                    EngagementRun.engagement_id == engagement_id,
                )
            )
        )
        return bool(await self._session.scalar(statement))

    async def get_by_id_for_run_for_update(
        self, strategy_id: UUID, run_id: UUID, engagement_id: UUID
    ) -> EngagementStrategy | None:
        statement = (
            self._strategy_for_run_statement(strategy_id, run_id, engagement_id)
            .with_for_update(of=EngagementStrategy)
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(statement)

    def _strategy_for_run_statement(
        self, strategy_id: UUID, run_id: UUID, engagement_id: UUID
    ) -> Select[tuple[EngagementStrategy]]:
        return (
            select(EngagementStrategy)
            .join(EngagementTarget)
            .join(EngagementRun)
            .options(
                selectinload(EngagementStrategy.hypothesis_associations).selectinload(
                    EngagementStrategyHypothesis.exploration_hypothesis
                )
            )
            .where(
                EngagementStrategy.id == strategy_id,
                EngagementTarget.engagement_run_id == run_id,
                EngagementRun.engagement_id == engagement_id,
            )
        )

    async def update_status(
        self, strategy: EngagementStrategy, status: EngagementStrategyStatus
    ) -> EngagementStrategy:
        strategy.status = status.value
        await self._session.flush()
        await self._session.refresh(strategy, attribute_names=["updated_at"])
        return strategy

    async def has_contact_discovery_runs(self, strategy_id: UUID) -> bool:
        statement = select(
            exists().where(
                EngagementContactDiscoveryRun.engagement_strategy_id == strategy_id
            )
        )
        return bool(await self._session.scalar(statement))

    async def delete_hypothesis_associations(self, strategy_id: UUID) -> None:
        await self._session.execute(
            delete(EngagementStrategyHypothesis).where(
                EngagementStrategyHypothesis.engagement_strategy_id == strategy_id
            )
        )

    async def delete(self, strategy: EngagementStrategy) -> None:
        await self._session.delete(strategy)
        await self._session.flush()

    async def lock_for_targets(
        self, target_ids: list[UUID]
    ) -> list[EngagementStrategy]:
        if not target_ids:
            return []
        statement = (
            select(EngagementStrategy)
            .where(EngagementStrategy.engagement_target_id.in_(target_ids))
            .with_for_update()
        )
        return list(await self._session.scalars(statement))

    async def finalize_selection(
        self, target_id: UUID, approved_ids: set[UUID]
    ) -> list[EngagementStrategy]:
        approved_case = case(
            (
                EngagementStrategy.id.in_(approved_ids),
                EngagementStrategyStatus.APPROVED.value,
            ),
            else_=EngagementStrategyStatus.DISCARDED.value,
        )
        statement = (
            update(EngagementStrategy)
            .where(
                EngagementStrategy.engagement_target_id == target_id,
                EngagementStrategy.status == EngagementStrategyStatus.PROPOSED.value,
            )
            .values(status=approved_case, updated_at=func.now())
            .returning(EngagementStrategy)
            .execution_options(synchronize_session="fetch", populate_existing=True)
        )
        updated = await self._session.scalars(statement)
        return sorted(updated, key=lambda strategy: (strategy.created_at, strategy.id))

    async def hypothesis_ids_for_strategy(self, strategy_id: UUID) -> set[UUID]:
        statement = select(
            EngagementStrategyHypothesis.exploration_hypothesis_id
        ).where(EngagementStrategyHypothesis.engagement_strategy_id == strategy_id)
        return set(await self._session.scalars(statement))
