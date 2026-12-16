"""Persistence operations for Engagement campaign definitions."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import Engagement, EngagementRun, Exploration
from virtual_company.domain.engagement.dtos import EngagementCreate, EngagementUpdate
from virtual_company.repositories._helpers import apply_updates, create_values
from virtual_company.repositories.exploration import (
    eligible_exploration_source_predicate,
)


class EngagementRepository:
    """Persist Engagement definitions without owning transaction boundaries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_source_exploration(self, exploration_id: UUID) -> bool:
        statement = (
            select(Exploration.id)
            .where(
                Exploration.id == exploration_id,
                eligible_exploration_source_predicate(Exploration.id),
            )
            .with_for_update(read=True, key_share=True)
        )
        return await self._session.scalar(statement) is not None

    async def source_exploration_exists(self, exploration_id: UUID) -> bool:
        return (
            await self._session.scalar(
                select(exists().where(Exploration.id == exploration_id))
            )
            is True
        )

    async def create(self, data: EngagementCreate) -> Engagement:
        engagement = Engagement(**create_values(data))
        self._session.add(engagement)
        await self._session.flush()
        return engagement

    async def get_by_id(self, engagement_id: UUID) -> Engagement | None:
        return await self._session.get(Engagement, engagement_id)

    async def get_by_id_for_update(self, engagement_id: UUID) -> Engagement | None:
        statement = (
            select(Engagement)
            .where(Engagement.id == engagement_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(statement)

    async def list_by_exploration_id(self, exploration_id: UUID) -> list[Engagement]:
        statement = (
            select(Engagement)
            .where(Engagement.exploration_id == exploration_id)
            .order_by(Engagement.created_at.asc(), Engagement.id.asc())
        )
        return list(await self._session.scalars(statement))

    async def list_page(
        self, exploration_id: UUID | None, limit: int, offset: int
    ) -> tuple[list[tuple[Engagement, str, int]], int]:
        run_counts = (
            select(
                EngagementRun.engagement_id.label("engagement_id"),
                func.count().label("run_count"),
            )
            .group_by(EngagementRun.engagement_id)
            .subquery()
        )
        filters = (
            []
            if exploration_id is None
            else [Engagement.exploration_id == exploration_id]
        )
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(Engagement).where(*filters)
            )
            or 0
        )
        statement = (
            select(
                Engagement, Exploration.name, func.coalesce(run_counts.c.run_count, 0)
            )
            .join(Exploration, Exploration.id == Engagement.exploration_id)
            .outerjoin(run_counts, run_counts.c.engagement_id == Engagement.id)
            .where(*filters)
            .order_by(Engagement.created_at.desc(), Engagement.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._session.execute(statement)).all()
        return [(campaign, name, count) for campaign, name, count in rows], total

    async def get_summary(
        self, engagement_id: UUID
    ) -> tuple[Engagement, str, int] | None:
        row = (
            await self._session.execute(
                select(Engagement, Exploration.name, func.count(EngagementRun.id))
                .join(Exploration, Exploration.id == Engagement.exploration_id)
                .outerjoin(EngagementRun, EngagementRun.engagement_id == Engagement.id)
                .where(Engagement.id == engagement_id)
                .group_by(Engagement.id, Exploration.id)
            )
        ).one_or_none()
        return row

    async def update(
        self, engagement: Engagement, data: EngagementUpdate
    ) -> Engagement:
        apply_updates(engagement, data)
        await self._session.flush()
        await self._session.refresh(engagement)
        return engagement

    async def has_runs(self, engagement_id: UUID) -> bool:
        statement = select(exists().where(EngagementRun.engagement_id == engagement_id))
        return bool(await self._session.scalar(statement))

    async def delete(self, engagement: Engagement) -> None:
        await self._session.delete(engagement)
        await self._session.flush()
