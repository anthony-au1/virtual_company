"""Application services for Engagement Contact Discovery and outreach records."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.models import (
    EngagementContact,
    EngagementContactDiscoveryRun,
    EngagementOutreachDraft,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryRunStatus,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementStrategyStatus,
    EngagementValidationError,
    OutreachChannel,
)
from virtual_company.domain.engagement.dtos import (
    ContactCreate,
    ContactDiscoveryExecutionResult,
    ContactDiscoveryRunCreate,
    ContactDiscoveryRunPage,
    ContactDiscoveryRunSummary,
    OutreachDraftCreate,
    OutreachDraftUpdate,
)
from virtual_company.observability.runtime import get_observability
from virtual_company.repositories.engagement_contact import (
    EngagementContactRepository,
)
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)
from virtual_company.repositories.workflow_execution import WorkflowExecutionRepository
from virtual_company.services.engagement_contact_roles import (
    require_usable_target_roles,
)

logger = logging.getLogger(__name__)


class EngagementContactDiscoveryDispatchError(RuntimeError):
    """Task publication failed; queued-state certainty is recorded explicitly."""

    def __init__(self, *, outcome_unknown: bool) -> None:
        self.outcome_unknown = outcome_unknown
        message = (
            "Execution publish outcome is unknown"
            if outcome_unknown
            else "Execution could not be scheduled"
        )
        super().__init__(message)


def _validate_draft_update(
    draft: EngagementOutreachDraft, data: OutreachDraftUpdate
) -> None:
    subject = data.subject if "subject" in data.model_fields_set else draft.subject
    channel = OutreachChannel(draft.channel)
    if channel is OutreachChannel.EMAIL and not subject:
        raise EngagementValidationError("EMAIL drafts require a subject")
    if channel is OutreachChannel.LINKEDIN and subject is not None:
        raise EngagementValidationError("LINKEDIN drafts must not have a subject")


class EngagementContactService:
    """Coordinate ownership validation for discovery results and drafts."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._contacts = EngagementContactRepository(session)
        self._strategies = EngagementStrategyRepository(session)

    async def _nested_discovery_run(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
        *,
        for_update: bool = False,
        ) -> EngagementContactDiscoveryRun:
        if not await self._strategies.exists_for_run(
            strategy_id, engagement_run_id, engagement_id
        ):
            raise EngagementNotFoundError("Engagement Strategy not found")
        run = await self._contacts.get_discovery_run_for_strategy(
            discovery_run_id, strategy_id, for_update=for_update
        )
        if run is None:
            raise EngagementNotFoundError("Contact Discovery Run not found")
        return run

    async def get_nested_discovery_run(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
    ) -> EngagementContactDiscoveryRun:
        return await self._nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, discovery_run_id
        )

    async def list_nested_contacts(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
    ) -> list[EngagementContact]:
        await self._nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, discovery_run_id
        )
        return await self._contacts.list_contacts(discovery_run_id)

    async def list_nested_drafts(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[EngagementOutreachDraft], int]:
        await self._nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, discovery_run_id
        )
        return await self._contacts.list_drafts_for_run(
            discovery_run_id, limit=limit, offset=offset
        )

    async def get_nested_draft(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
        draft_id: UUID,
    ) -> EngagementOutreachDraft:
        await self._nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, discovery_run_id
        )
        draft = await self._contacts.get_draft_for_run(draft_id, discovery_run_id)
        if draft is None:
            raise EngagementNotFoundError("Outreach Draft not found")
        return draft

    async def update_nested_draft(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
        draft_id: UUID,
        data: OutreachDraftUpdate,
    ) -> EngagementOutreachDraft:
        async with self._session.begin():
            await self._nested_discovery_run(
                engagement_id,
                engagement_run_id,
                strategy_id,
                discovery_run_id,
                for_update=True,
            )
            draft = await self._contacts.get_draft_for_run(
                draft_id, discovery_run_id, for_update=True
            )
            if draft is None:
                raise EngagementNotFoundError("Outreach Draft not found")
            _validate_draft_update(draft, data)
            updated = await self._contacts.update_draft(draft, data)
        get_observability().event(
            "engagement_outreach_draft_updated",
            engagement_contact_id=str(updated.engagement_contact_id),
            engagement_outreach_draft_id=str(draft_id),
        )
        return updated

    async def delete_nested_draft(
        self,
        engagement_id: UUID,
        engagement_run_id: UUID,
        strategy_id: UUID,
        discovery_run_id: UUID,
        draft_id: UUID,
    ) -> bool:
        async with self._session.begin():
            await self._nested_discovery_run(
                engagement_id,
                engagement_run_id,
                strategy_id,
                discovery_run_id,
                for_update=True,
            )
            draft = await self._contacts.get_draft_for_run(
                draft_id, discovery_run_id, for_update=True
            )
            if draft is None:
                raise EngagementNotFoundError("Outreach Draft not found")
            await self._contacts.delete_draft(draft)
        get_observability().event(
            "engagement_outreach_draft_deleted",
            engagement_contact_id=str(draft.engagement_contact_id),
            engagement_outreach_draft_id=str(draft_id),
        )
        return True

    async def create_discovery_run(
        self,
        data: ContactDiscoveryRunCreate,
        *,
        engagement_id: UUID,
        engagement_run_id: UUID,
    ) -> EngagementContactDiscoveryRun:
        from virtual_company.services.engagement_contact_discovery import (
            _project_context,
        )

        async with self._session.begin():
            strategy = await self._strategies.get_by_id_for_run_for_update(
                data.engagement_strategy_id, engagement_run_id, engagement_id
            )
            if strategy is None:
                raise EngagementNotFoundError("Engagement strategy not found")
            if strategy.status != EngagementStrategyStatus.APPROVED.value:
                raise EngagementConflictError(
                    "Contact Discovery requires an approved strategy"
                )
            require_usable_target_roles(strategy.target_roles)
            context = await self._strategies.get_discovery_context(
                data.engagement_strategy_id
            )
            if context is None:
                raise EngagementNotFoundError("Engagement strategy not found")
            _project_context(context)
            run = await self._contacts.create_discovery_run(data)
        get_observability().event(
            "engagement_contact_discovery_run_created",
            engagement_strategy_id=str(data.engagement_strategy_id),
            engagement_contact_discovery_run_id=str(run.id),
            outcome=ContactDiscoveryRunStatus.QUEUED.value.lower(),
        )
        return run

    async def schedule_discovery_run(
        self,
        run_id: UUID,
        strategy_id: UUID,
        *,
        engagement_id: UUID,
        engagement_run_id: UUID,
    ) -> ContactDiscoveryExecutionResult:
        """Register and publish an existing Discovery Run after commit."""
        from virtual_company.services.engagement_contact_discovery import (
            _project_context,
        )
        from virtual_company.task_queue.workflow_types import WorkflowType

        workflow_type = WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY.value
        async with self._session.begin():
            run = await self._contacts.get_discovery_run_for_update(run_id)
            if run is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            if run.engagement_strategy_id != strategy_id:
                raise EngagementOwnershipError(
                    "Contact Discovery Run belongs to another Strategy"
                )
            if not await self._strategies.exists_for_run(
                strategy_id, engagement_run_id, engagement_id
            ):
                raise EngagementNotFoundError("Engagement Strategy not found")
            if run.status != ContactDiscoveryRunStatus.QUEUED.value:
                raise EngagementConflictError(
                    "Contact Discovery Run is not eligible for execution"
                )
            if await self._contacts.has_contacts(run_id):
                raise EngagementConflictError(
                    "Contact Discovery Run already has results"
                )
            if await self._contacts.has_execution(run_id):
                raise EngagementConflictError(
                    "Contact Discovery Run already has an execution"
                )
            strategy = await self._strategies.get_discovery_context(strategy_id)
            if strategy is None:
                raise EngagementNotFoundError("Engagement Strategy not found")
            if strategy.status != EngagementStrategyStatus.APPROVED.value:
                raise EngagementConflictError(
                    "Contact Discovery requires an approved Strategy"
                )
            _project_context(strategy)
            execution = await WorkflowExecutionRepository(self._session).create_queued(
                workflow_type, run_id
            )
            execution_id = execution.id

        from virtual_company.task_queue.publisher import (
            WorkflowTaskPublicationError,
            publish_workflow_task,
        )

        try:
            await publish_workflow_task(WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY, run_id)
        except WorkflowTaskPublicationError as error:
            if not error.outcome_unknown:
                try:
                    async with self._session.begin():
                        await WorkflowExecutionRepository(self._session).fail_queued(
                            workflow_type, run_id
                        )
                except Exception as transition_error:  # noqa: BLE001
                    logger.error(
                        "engagement_contact_discovery_enqueue_compensation_failed",
                        extra={
                            "context": {
                                "run_id": str(run_id),
                                "error_type": type(transition_error).__name__,
                            }
                        },
                    )
            raise EngagementContactDiscoveryDispatchError(
                outcome_unknown=error.outcome_unknown
            ) from None
        get_observability().event(
            "engagement_contact_discovery_scheduled",
            engagement_contact_discovery_run_id=str(run_id),
            workflow_execution_id=str(execution_id),
        )
        async with self._session.begin():
            persisted_run = await self._contacts.get_discovery_run_for_strategy(
                run_id, strategy_id
            )
        if persisted_run is None:
            raise EngagementNotFoundError("Contact Discovery Run not found")
        return ContactDiscoveryExecutionResult(
            id=persisted_run.id,
            engagement_strategy_id=persisted_run.engagement_strategy_id,
            status=ContactDiscoveryRunStatus(persisted_run.status),
            error_message=persisted_run.error_message,
            created_at=persisted_run.created_at,
            started_at=persisted_run.started_at,
            completed_at=persisted_run.completed_at,
            updated_at=persisted_run.updated_at,
            workflow_execution_id=execution_id,
        )

    async def get_discovery_run(
        self, run_id: UUID
    ) -> EngagementContactDiscoveryRun | None:
        return await self._contacts.get_discovery_run(run_id)

    async def get_discovery_run_for_strategy(
        self, run_id: UUID, strategy_id: UUID
    ) -> EngagementContactDiscoveryRun | None:
        return await self._contacts.get_discovery_run_for_strategy(run_id, strategy_id)

    async def list_discovery_runs(
        self,
        strategy_id: UUID,
        limit: int = 50,
        offset: int = 0,
        *,
        engagement_id: UUID,
        engagement_run_id: UUID,
    ) -> ContactDiscoveryRunPage:
        if not await self._strategies.exists_for_run(
            strategy_id, engagement_run_id, engagement_id
        ):
            raise EngagementNotFoundError("Engagement strategy not found")
        rows, total = await self._contacts.list_discovery_runs(
            strategy_id, limit, offset
        )
        return ContactDiscoveryRunPage(
            items=[
                ContactDiscoveryRunSummary(
                    id=run.id,
                    engagement_strategy_id=run.engagement_strategy_id,
                    status=ContactDiscoveryRunStatus(run.status),
                    error_message=run.error_message,
                    created_at=run.created_at,
                    started_at=run.started_at,
                    completed_at=run.completed_at,
                    updated_at=run.updated_at,
                    contact_count=int(contact_count),
                )
                for run, contact_count in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def create_contact(
        self, run_id: UUID, data: ContactCreate
    ) -> EngagementContact:
        async with self._session.begin():
            run = await self._contacts.get_discovery_run_for_update(run_id)
            if run is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            contact = await self._contacts.create_contact(run_id, data)
        get_observability().event(
            "engagement_contact_saved",
            engagement_contact_discovery_run_id=str(run_id),
            engagement_contact_id=str(contact.id),
            outcome="success",
        )
        return contact

    async def create_contacts(
        self, run_id: UUID, data: list[ContactCreate]
    ) -> list[EngagementContact]:
        async with self._session.begin():
            run = await self._contacts.get_discovery_run_for_update(run_id)
            if run is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            contacts = await self._contacts.create_contacts(run_id, data)
        get_observability().event(
            "engagement_contacts_saved",
            engagement_contact_discovery_run_id=str(run_id),
            contact_count=len(contacts),
            outcome="success",
        )
        return contacts

    async def list_contacts(self, run_id: UUID) -> list[EngagementContact]:
        if await self._contacts.get_discovery_run(run_id) is None:
            raise EngagementNotFoundError("Contact Discovery Run not found")
        return await self._contacts.list_contacts(run_id)

    async def list_contacts_for_strategy(
        self, run_id: UUID, strategy_id: UUID
    ) -> list[EngagementContact] | None:
        if await self.get_discovery_run_for_strategy(run_id, strategy_id) is None:
            return None
        return await self._contacts.list_contacts(run_id)

    async def get_contact(
        self, run_id: UUID, contact_id: UUID
    ) -> EngagementContact | None:
        return await self._contacts.get_contact_for_run(contact_id, run_id)

    async def delete_discovery_run(self, run_id: UUID) -> bool:
        async with self._session.begin():
            run = await self._contacts.get_discovery_run_for_update(run_id)
            if run is None:
                return False
            if await self._contacts.has_active_execution(run_id):
                raise EngagementConflictError(
                    "Contact Discovery Run cannot be deleted while execution is active"
                )
            if await self._contacts.has_drafts_for_discovery_run(run_id):
                raise EngagementConflictError(
                    "Contact Discovery Run cannot be deleted while saved Outreach Drafts exist"
                )
            await self._contacts.delete_discovery_run_tree(run)
        get_observability().event(
            "engagement_contact_discovery_run_deleted",
            engagement_contact_discovery_run_id=str(run_id),
        )
        return True

    async def delete_contact(self, run_id: UUID, contact_id: UUID) -> bool:
        async with self._session.begin():
            run = await self._contacts.get_discovery_run_for_update(run_id)
            if run is None:
                return False
            contact = await self._contacts.get_contact_for_run_for_update(
                contact_id, run_id
            )
            if contact is None:
                return False
            if await self._contacts.has_drafts_for_contact(contact_id):
                raise EngagementConflictError(
                    "Contact cannot be deleted while Outreach Drafts exist"
                )
            await self._contacts.delete_contact(contact)
        get_observability().event(
            "engagement_contact_deleted",
            engagement_contact_discovery_run_id=str(run_id),
            engagement_contact_id=str(contact_id),
        )
        return True

    async def create_draft(
        self, run_id: UUID, contact_id: UUID, data: OutreachDraftCreate
    ) -> EngagementOutreachDraft:
        async with self._session.begin():
            run = await self._contacts.get_discovery_run_for_update(run_id)
            if run is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            contact = await self._contacts.get_contact_for_run_for_update(
                contact_id, run_id
            )
            if contact is None:
                raise EngagementOwnershipError(
                    "Contact does not belong to the requested Contact Discovery Run"
                )
            draft = await self._contacts.create_draft(contact_id, data)
        get_observability().event(
            "engagement_outreach_draft_saved",
            engagement_contact_id=str(contact_id),
            engagement_outreach_draft_id=str(draft.id),
            outcome="success",
        )
        return draft
