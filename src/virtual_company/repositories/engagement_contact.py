"""Persistence operations for Contact Discovery, contacts, and outreach drafts."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import (
    EngagementContact,
    EngagementContactDiscoveryRun,
    EngagementOutreachDraft,
    WorkflowExecution,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryRunStatus,
    OutreachChannel,
    OutreachMessageType,
)
from virtual_company.domain.engagement.dtos import (
    ContactCreate,
    ContactDiscoveryRunCreate,
    OutreachDraftCreate,
    OutreachDraftUpdate,
)
from virtual_company.repositories._helpers import apply_updates
from virtual_company.repositories.workflow_execution import WorkflowExecutionStatus
from virtual_company.task_queue.workflow_types import WorkflowType


class EngagementContactRepository:
    """Persist discovery results and drafts without owning transactions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_discovery_run(
        self, data: ContactDiscoveryRunCreate
    ) -> EngagementContactDiscoveryRun:
        run = EngagementContactDiscoveryRun(
            engagement_strategy_id=data.engagement_strategy_id,
            status=ContactDiscoveryRunStatus.QUEUED.value,
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def get_discovery_run(
        self, run_id: UUID
    ) -> EngagementContactDiscoveryRun | None:
        return await self._session.get(EngagementContactDiscoveryRun, run_id)

    async def get_discovery_run_for_strategy(
        self, run_id: UUID, strategy_id: UUID, *, for_update: bool = False
    ) -> EngagementContactDiscoveryRun | None:
        statement = select(EngagementContactDiscoveryRun).where(
            EngagementContactDiscoveryRun.id == run_id,
            EngagementContactDiscoveryRun.engagement_strategy_id == strategy_id,
        )
        if for_update:
            statement = statement.with_for_update().execution_options(
                populate_existing=True
            )
        return await self._session.scalar(statement)

    async def get_discovery_run_detail_for_strategy(
        self, run_id: UUID, strategy_id: UUID
    ) -> tuple[EngagementContactDiscoveryRun, UUID | None] | None:
        """Load a scoped Run and its persisted execution ID in one query."""
        statement = (
            select(EngagementContactDiscoveryRun, WorkflowExecution.id)
            .outerjoin(
                WorkflowExecution,
                (WorkflowExecution.workflow_type == WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value)
                & (WorkflowExecution.run_id == EngagementContactDiscoveryRun.id),
            )
            .where(
                EngagementContactDiscoveryRun.id == run_id,
                EngagementContactDiscoveryRun.engagement_strategy_id == strategy_id,
            )
        )
        result = (await self._session.execute(statement)).one_or_none()
        if result is None:
            return None
        run, workflow_execution_id = result
        return run, workflow_execution_id

    async def get_discovery_run_for_update(
        self, run_id: UUID
    ) -> EngagementContactDiscoveryRun | None:
        statement = (
            select(EngagementContactDiscoveryRun)
            .where(EngagementContactDiscoveryRun.id == run_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(statement)

    async def has_contacts(self, run_id: UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(exists().where(EngagementContact.discovery_run_id == run_id))
            )
        )

    async def list_discovery_runs(
        self, strategy_id: UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[tuple[EngagementContactDiscoveryRun, int]], int]:
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(EngagementContactDiscoveryRun)
                .where(
                    EngagementContactDiscoveryRun.engagement_strategy_id == strategy_id
                )
            )
            or 0
        )
        page = (
            select(EngagementContactDiscoveryRun.id)
            .where(EngagementContactDiscoveryRun.engagement_strategy_id == strategy_id)
            .order_by(
                EngagementContactDiscoveryRun.created_at.desc(),
                EngagementContactDiscoveryRun.id.desc(),
            )
            .limit(limit)
            .offset(offset)
            .subquery()
        )
        contact_counts = (
            select(
                EngagementContact.discovery_run_id.label("run_id"),
                func.count(EngagementContact.id).label("contact_count"),
            )
            .join(page, page.c.id == EngagementContact.discovery_run_id)
            .group_by(EngagementContact.discovery_run_id)
            .subquery()
        )
        statement = (
            select(
                EngagementContactDiscoveryRun,
                func.coalesce(contact_counts.c.contact_count, 0),
            )
            .outerjoin(
                contact_counts,
                contact_counts.c.run_id == EngagementContactDiscoveryRun.id,
            )
            .join(page, page.c.id == EngagementContactDiscoveryRun.id)
            .order_by(
                EngagementContactDiscoveryRun.created_at.desc(),
                EngagementContactDiscoveryRun.id.desc(),
            )
        )
        return (await self._session.execute(statement)).all(), total

    async def has_active_execution(self, run_id: UUID) -> bool:
        # Read-only compatibility lookup for the Phase 6 discovery workflow type.
        statement = select(
            exists().where(
                WorkflowExecution.workflow_type
                == WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value,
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

    async def has_execution(self, run_id: UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(
                    exists().where(
                        WorkflowExecution.workflow_type
                        == WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value,
                        WorkflowExecution.run_id == run_id,
                    )
                )
            )
        )

    async def has_drafts_for_discovery_run(self, run_id: UUID) -> bool:
        statement = select(
            exists(
                select(1)
                .select_from(EngagementOutreachDraft)
                .join(
                    EngagementContact,
                    EngagementContact.id
                    == EngagementOutreachDraft.engagement_contact_id,
                )
                .where(EngagementContact.discovery_run_id == run_id)
            )
        )
        return bool(await self._session.scalar(statement))

    async def delete_discovery_run_tree(
        self, run: EngagementContactDiscoveryRun
    ) -> None:
        await self._session.execute(
            delete(EngagementContact).where(
                EngagementContact.discovery_run_id == run.id
            )
        )
        await self._session.delete(run)
        await self._session.flush()

    async def create_contact(
        self, run_id: UUID, data: ContactCreate
    ) -> EngagementContact:
        (contact,) = await self.create_contacts(run_id, [data])
        return contact

    async def create_contacts(
        self, run_id: UUID, data: list[ContactCreate]
    ) -> list[EngagementContact]:
        contacts = [
            EngagementContact(
                discovery_run_id=run_id,
                full_name=item.full_name,
                rank=item.rank,
                job_title=item.job_title,
                company_name=item.company_name,
                email=item.email,
                linkedin_url=item.linkedin_url,
                source_urls=[source.model_dump() for source in item.source_urls],
                discovery_reason=item.discovery_reason,
                verification_status=item.verification_status.value,
            )
            for item in data
        ]
        self._session.add_all(contacts)
        await self._session.flush()
        return contacts

    async def get_contact(self, contact_id: UUID) -> EngagementContact | None:
        return await self._session.get(EngagementContact, contact_id)

    async def get_contact_for_run(
        self, contact_id: UUID, run_id: UUID
    ) -> EngagementContact | None:
        statement = select(EngagementContact).where(
            EngagementContact.id == contact_id,
            EngagementContact.discovery_run_id == run_id,
        )
        return await self._session.scalar(statement)

    async def get_contact_for_run_for_update(
        self, contact_id: UUID, run_id: UUID
    ) -> EngagementContact | None:
        statement = (
            select(EngagementContact)
            .where(
                EngagementContact.id == contact_id,
                EngagementContact.discovery_run_id == run_id,
            )
            .with_for_update()
        )
        return await self._session.scalar(statement)

    async def list_contacts(self, run_id: UUID) -> list[EngagementContact]:
        statement = (
            select(EngagementContact)
            .where(EngagementContact.discovery_run_id == run_id)
            .order_by(
                EngagementContact.rank.asc().nulls_last(),
                EngagementContact.created_at.asc(),
                EngagementContact.id.asc(),
            )
        )
        return list(await self._session.scalars(statement))

    async def get_contacts_for_run_ids(
        self, run_id: UUID, contact_ids: list[UUID]
    ) -> list[EngagementContact]:
        if not contact_ids:
            return []
        statement = (
            select(EngagementContact)
            .where(
                EngagementContact.discovery_run_id == run_id,
                EngagementContact.id.in_(contact_ids),
            )
            .order_by(
                EngagementContact.rank.asc().nulls_last(),
                EngagementContact.created_at.asc(),
                EngagementContact.id.asc(),
            )
        )
        return list(await self._session.scalars(statement))

    async def has_drafts_for_contact(self, contact_id: UUID) -> bool:
        statement = select(
            exists().where(EngagementOutreachDraft.engagement_contact_id == contact_id)
        )
        return bool(await self._session.scalar(statement))

    async def delete_contact(self, contact: EngagementContact) -> None:
        await self._session.delete(contact)
        await self._session.flush()

    async def create_draft(
        self, contact_id: UUID, data: OutreachDraftCreate
    ) -> EngagementOutreachDraft:
        draft = EngagementOutreachDraft(
            engagement_contact_id=contact_id,
            message_type=data.message_type.value,
            channel=data.channel.value,
            subject=data.subject,
            body=data.body,
        )
        self._session.add(draft)
        await self._session.flush()
        return draft

    async def list_drafts_for_run(
        self, run_id: UUID, *, limit: int, offset: int
    ) -> tuple[list[EngagementOutreachDraft], int]:
        base = (
            select(EngagementOutreachDraft)
            .join(EngagementContact)
            .where(EngagementContact.discovery_run_id == run_id)
        )
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(base.subquery())
            )
            or 0
        )
        statement = (
            base.order_by(
                EngagementOutreachDraft.created_at.desc(),
                EngagementOutreachDraft.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(await self._session.scalars(statement)), total

    async def get_draft_for_run(
        self, draft_id: UUID, run_id: UUID, *, for_update: bool = False
    ) -> EngagementOutreachDraft | None:
        statement = (
            select(EngagementOutreachDraft)
            .join(EngagementContact)
            .where(
                EngagementOutreachDraft.id == draft_id,
                EngagementContact.discovery_run_id == run_id,
            )
        )
        if for_update:
            statement = statement.with_for_update(
                of=EngagementOutreachDraft
            ).execution_options(
                populate_existing=True
            )
        return await self._session.scalar(statement)

    async def get_drafts_for_run_ids(
        self, run_id: UUID, draft_ids: list[UUID]
    ) -> list[EngagementOutreachDraft]:
        if not draft_ids:
            return []
        statement = (
            select(EngagementOutreachDraft)
            .join(EngagementContact)
            .where(
                EngagementContact.discovery_run_id == run_id,
                EngagementOutreachDraft.id.in_(draft_ids),
            )
            .order_by(
                EngagementOutreachDraft.created_at.desc(),
                EngagementOutreachDraft.id.desc(),
            )
        )
        return list(await self._session.scalars(statement))

    async def get_latest_initial_drafts_for_contacts(
        self,
        run_id: UUID,
        contact_ids: list[UUID],
        channel: OutreachChannel,
    ) -> list[EngagementOutreachDraft]:
        """Return the latest same-channel INITIAL draft for each scoped contact."""
        if not contact_ids:
            return []
        statement = (
            select(EngagementOutreachDraft)
            .join(EngagementContact)
            .where(
                EngagementContact.discovery_run_id == run_id,
                EngagementContact.id.in_(contact_ids),
                EngagementOutreachDraft.message_type
                == OutreachMessageType.INITIAL.value,
                EngagementOutreachDraft.channel == channel.value,
            )
            .distinct(EngagementOutreachDraft.engagement_contact_id)
            .order_by(
                EngagementOutreachDraft.engagement_contact_id,
                EngagementOutreachDraft.created_at.desc(),
                EngagementOutreachDraft.id.desc(),
            )
        )
        return list(await self._session.scalars(statement))

    async def update_draft(
        self, draft: EngagementOutreachDraft, data: OutreachDraftUpdate
    ) -> EngagementOutreachDraft:
        apply_updates(draft, data)
        await self._session.flush()
        await self._session.refresh(draft)
        return draft

    async def delete_draft(self, draft: EngagementOutreachDraft) -> None:
        await self._session.delete(draft)
        await self._session.flush()
