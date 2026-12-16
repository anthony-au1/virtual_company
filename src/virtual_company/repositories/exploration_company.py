"""Persistence operations for company membership in Exploration runs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from virtual_company.db.models import (
    ExplorationCompany,
    ExplorationHypothesis,
    ExplorationRun,
    ResearchCompany,
)
from virtual_company.domain.exploration.run import ExplorationRunStatus
from virtual_company.repositories._helpers import create_values
from virtual_company.repositories.dtos import ExplorationCompanyCreate


class ExplorationCompanyRepository:
    """Provide asynchronous persistence operations for run companies."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: ExplorationCompanyCreate) -> ExplorationCompany:
        link = ExplorationCompany(**create_values(data))
        self._session.add(link)
        await self._session.flush()
        await self._session.refresh(link)
        return link

    async def create_many(
        self, exploration_run_id: UUID, company_ids: list[UUID]
    ) -> list[ExplorationCompany]:
        """Stage the selected company references together and flush atomically."""
        links = [
            ExplorationCompany(
                exploration_run_id=exploration_run_id, company_id=company_id
            )
            for company_id in company_ids
        ]
        self._session.add_all(links)
        await self._session.flush()
        return links

    async def get_by_id(self, link_id: UUID) -> ExplorationCompany | None:
        return await self._session.get(ExplorationCompany, link_id)

    async def get_for_exploration(
        self, link_id: UUID, exploration_id: UUID
    ) -> ExplorationCompany | None:
        statement = (
            select(ExplorationCompany)
            .join(ExplorationRun)
            .options(selectinload(ExplorationCompany.company))
            .where(
                ExplorationCompany.id == link_id,
                ExplorationRun.exploration_id == exploration_id,
            )
        )
        return await self._session.scalar(statement)

    async def get_by_run_and_company(
        self, exploration_run_id: UUID, company_id: UUID
    ) -> ExplorationCompany | None:
        statement = (
            select(ExplorationCompany)
            .options(selectinload(ExplorationCompany.company))
            .where(
                ExplorationCompany.exploration_run_id == exploration_run_id,
                ExplorationCompany.company_id == company_id,
            )
        )
        return await self._session.scalar(statement)

    async def list_by_run_id(self, run_id: UUID) -> list[ExplorationCompany]:
        statement = (
            select(ExplorationCompany)
            .options(selectinload(ExplorationCompany.company))
            .where(ExplorationCompany.exploration_run_id == run_id)
            .order_by(ExplorationCompany.id.asc())
        )
        return list(await self._session.scalars(statement))

    async def list_page_by_run(
        self,
        exploration_id: UUID,
        run_id: UUID,
        limit: int,
        offset: int,
        *,
        eligible_for_engagement: bool,
    ) -> tuple[list[tuple[ExplorationCompany, ResearchCompany, int]], int]:
        """Return one scoped page with selectable-hypothesis counts."""
        from sqlalchemy import func

        filters = [
            ExplorationCompany.exploration_run_id == run_id,
            ExplorationRun.id == run_id,
            ExplorationRun.exploration_id == exploration_id,
        ]
        has_hypothesis = exists(
            select(ExplorationHypothesis.id).where(
                ExplorationHypothesis.exploration_company_id == ExplorationCompany.id
            )
        )
        if eligible_for_engagement:
            filters.extend(
                [
                    ExplorationRun.status == ExplorationRunStatus.COMPLETED.value,
                    has_hypothesis,
                ]
            )
        base = (
            select(ExplorationCompany.id)
            .join(
                ExplorationRun,
                ExplorationRun.id == ExplorationCompany.exploration_run_id,
            )
            .where(*filters)
        )
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(base.subquery())
            )
            or 0
        )
        page = (
            base.order_by(ExplorationCompany.id.asc())
            .limit(limit)
            .offset(offset)
            .subquery()
        )
        counts = (
            select(
                ExplorationHypothesis.exploration_company_id.label("company_link_id"),
                func.count(ExplorationHypothesis.id).label("hypothesis_count"),
            )
            .join(page, page.c.id == ExplorationHypothesis.exploration_company_id)
            .group_by(ExplorationHypothesis.exploration_company_id)
            .subquery()
        )
        statement = (
            select(
                ExplorationCompany,
                ResearchCompany,
                func.coalesce(counts.c.hypothesis_count, 0),
            )
            .join(page, page.c.id == ExplorationCompany.id)
            .join(ResearchCompany, ResearchCompany.id == ExplorationCompany.company_id)
            .outerjoin(counts, counts.c.company_link_id == ExplorationCompany.id)
            .order_by(ExplorationCompany.id.asc())
        )
        rows = (await self._session.execute(statement)).all()
        return [(link, company, count) for link, company, count in rows], total
