"""Persistence operations for Engagement campaign definitions."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import Engagement, EngagementRun, Exploration
from virtual_company.domain.engagement.dtos import EngagementCreate, EngagementUpdate
from virtual_company.repositories._helpers import apply_updates, create_values


class EngagementRepository:
    """Persist Engagement definitions without owning transaction boundaries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_source_exploration(self, exploration_id: UUID) -> bool:
        statement = (
            select(Exploration.id)
            .where(Exploration.id == exploration_id)
            .with_for_update(read=True, key_share=True)
        )
        return await self._session.scalar(statement) is not None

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

    async def list_by_exploration_id(
        self, exploration_id: UUID
    ) -> list[Engagement]:
        statement = (
            select(Engagement)
            .where(Engagement.exploration_id == exploration_id)
            .order_by(Engagement.created_at.asc(), Engagement.id.asc())
        )
        return list(await self._session.scalars(statement))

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
