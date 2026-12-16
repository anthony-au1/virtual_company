"""Persistence operations for Explorations."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from virtual_company.db.models import (
    Engagement,
    Exploration,
    ExplorationCompany,
    ExplorationHypothesis,
    ExplorationObligation,
    ExplorationRun,
)
from virtual_company.domain.exploration.run import ExplorationRunStatus
from virtual_company.repositories._helpers import apply_updates, create_values
from virtual_company.repositories.dtos import ExplorationCreate, ExplorationUpdate


def eligible_exploration_source_predicate(
    exploration_id: UUID | InstrumentedAttribute[UUID],
) -> ColumnElement[bool]:
    """SQL predicate for an Exploration with a completed, selectable source."""
    return exists(
        select(ExplorationRun.id)
        .where(
            ExplorationRun.exploration_id == exploration_id,
            ExplorationRun.status == ExplorationRunStatus.COMPLETED.value,
        )
        .where(
            exists(
                select(ExplorationCompany.id)
                .where(ExplorationCompany.exploration_run_id == ExplorationRun.id)
                .where(
                    exists(
                        select(ExplorationHypothesis.id).where(
                            ExplorationHypothesis.exploration_company_id
                            == ExplorationCompany.id
                        )
                    )
                )
            )
        )
    )


class ExplorationRepository:
    """Provide asynchronous persistence operations for Explorations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: ExplorationCreate) -> Exploration:
        exploration = Exploration(**create_values(data))
        self._session.add(exploration)
        await self._session.flush()
        await self._session.refresh(exploration)
        return exploration

    async def get_by_id(self, exploration_id: UUID) -> Exploration | None:
        return await self._session.get(Exploration, exploration_id)

    async def get_by_id_for_update(self, exploration_id: UUID) -> Exploration | None:
        statement = (
            select(Exploration)
            .where(Exploration.id == exploration_id)
            .with_for_update()
        )
        return await self._session.scalar(statement)

    async def list(
        self, limit: int = 50, offset: int = 0, eligible_for_engagement: bool = False
    ) -> tuple[list[Exploration], int]:
        eligible = eligible_exploration_source_predicate(Exploration.id)
        filters = [eligible] if eligible_for_engagement else []
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(Exploration).where(*filters)
            )
            or 0
        )
        statement = (
            select(Exploration)
            .where(*filters)
            .order_by(Exploration.created_at.desc(), Exploration.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(await self._session.scalars(statement)), total

    async def update(
        self, exploration_id: UUID, data: ExplorationUpdate
    ) -> Exploration | None:
        exploration = await self.get_by_id(exploration_id)
        if exploration is None:
            return None
        apply_updates(exploration, data)
        await self._session.flush()
        await self._session.refresh(exploration)
        return exploration

    async def delete(self, exploration: Exploration) -> None:
        await self._session.delete(exploration)
        await self._session.flush()

    async def has_engagements(self, exploration_id: UUID) -> bool:
        statement = select(exists().where(Engagement.exploration_id == exploration_id))
        return bool(await self._session.scalar(statement))

    async def list_obligations(
        self, exploration_id: UUID
    ) -> list[ExplorationObligation]:
        statement = select(ExplorationObligation).where(
            ExplorationObligation.exploration_id == exploration_id
        )
        return list(await self._session.scalars(statement))
