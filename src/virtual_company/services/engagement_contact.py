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
    ContactDiscoveryRunCreate,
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


class EngagementContactService:
    """Coordinate ownership validation for discovery results and drafts."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._contacts = EngagementContactRepository(session)
        self._strategies = EngagementStrategyRepository(session)

    async def create_discovery_run(
        self, data: ContactDiscoveryRunCreate
    ) -> EngagementContactDiscoveryRun:
        from virtual_company.services.engagement_contact_discovery import (
            _project_context,
        )

        async with self._session.begin():
            strategy = await self._strategies.get_by_id_for_update(
                data.engagement_strategy_id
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

    async def schedule_discovery_run(self, run_id: UUID, strategy_id: UUID) -> UUID:
        """Register durably, commit, then publish an existing Discovery Run."""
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

        from redis.exceptions import ResponseError
        from taskiq import SendTaskError

        from virtual_company.task_queue.tasks import execute_workflow

        try:
            await execute_workflow.kiq(workflow_type, str(run_id))
        except Exception as error:  # noqa: BLE001 - preserve queue ambiguity semantics
            if isinstance(error, SendTaskError) and isinstance(
                error.__cause__, ResponseError
            ):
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
                outcome_unknown=not (
                    isinstance(error, SendTaskError)
                    and isinstance(error.__cause__, ResponseError)
                )
            ) from None
        get_observability().event(
            "engagement_contact_discovery_scheduled",
            engagement_contact_discovery_run_id=str(run_id),
            workflow_execution_id=str(execution_id),
        )
        return execution_id

    async def get_discovery_run(
        self, run_id: UUID
    ) -> EngagementContactDiscoveryRun | None:
        return await self._contacts.get_discovery_run(run_id)

    async def get_discovery_run_for_strategy(
        self, run_id: UUID, strategy_id: UUID
    ) -> EngagementContactDiscoveryRun | None:
        run = await self._contacts.get_discovery_run(run_id)
        if run is None or run.engagement_strategy_id != strategy_id:
            return None
        return run

    async def list_discovery_runs(
        self, strategy_id: UUID
    ) -> list[EngagementContactDiscoveryRun]:
        if await self._strategies.get_by_id(strategy_id) is None:
            raise EngagementNotFoundError("Engagement strategy not found")
        return await self._contacts.list_discovery_runs(strategy_id)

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

    async def list_drafts(
        self, run_id: UUID, contact_id: UUID
    ) -> list[EngagementOutreachDraft]:
        if await self._contacts.get_contact_for_run(contact_id, run_id) is None:
            raise EngagementOwnershipError(
                "Contact does not belong to the requested Contact Discovery Run"
            )
        return await self._contacts.list_drafts(contact_id)

    async def list_drafts_for_run(
        self, run_id: UUID, *, limit: int, offset: int
    ) -> tuple[list[EngagementOutreachDraft], int]:
        if await self._contacts.get_discovery_run(run_id) is None:
            raise EngagementNotFoundError("Contact Discovery Run not found")
        return await self._contacts.list_drafts_for_run(
            run_id, limit=limit, offset=offset
        )

    async def get_drafts_for_run_ids(
        self, run_id: UUID, draft_ids: list[UUID]
    ) -> list[EngagementOutreachDraft]:
        return await self._contacts.get_drafts_for_run_ids(run_id, draft_ids)

    async def get_draft_for_run(
        self, run_id: UUID, draft_id: UUID
    ) -> EngagementOutreachDraft | None:
        if await self._contacts.get_discovery_run(run_id) is None:
            raise EngagementNotFoundError("Contact Discovery Run not found")
        return await self._contacts.get_draft_for_run(draft_id, run_id)

    async def update_draft_for_run(
        self, run_id: UUID, draft_id: UUID, data: OutreachDraftUpdate
    ) -> EngagementOutreachDraft | None:
        async with self._session.begin():
            if await self._contacts.get_discovery_run_for_update(run_id) is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            draft = await self._contacts.get_draft_for_run(
                draft_id, run_id, for_update=True
            )
            if draft is None:
                return None
            subject = data.subject if "subject" in data.model_fields_set else draft.subject
            channel = OutreachChannel(draft.channel)
            if channel is OutreachChannel.EMAIL and not subject:
                raise EngagementValidationError("EMAIL drafts require a subject")
            if channel is OutreachChannel.LINKEDIN and subject is not None:
                raise EngagementValidationError("LINKEDIN drafts must not have a subject")
            updated = await self._contacts.update_draft(draft, data)
        get_observability().event(
            "engagement_outreach_draft_updated",
            engagement_contact_id=str(updated.engagement_contact_id),
            engagement_outreach_draft_id=str(draft_id),
        )
        return updated

    async def delete_draft_for_run(self, run_id: UUID, draft_id: UUID) -> bool:
        async with self._session.begin():
            if await self._contacts.get_discovery_run_for_update(run_id) is None:
                raise EngagementNotFoundError("Contact Discovery Run not found")
            draft = await self._contacts.get_draft_for_run(
                draft_id, run_id, for_update=True
            )
            if draft is None:
                return False
            await self._contacts.delete_draft(draft)
        get_observability().event(
            "engagement_outreach_draft_deleted",
            engagement_contact_id=str(draft.engagement_contact_id),
            engagement_outreach_draft_id=str(draft_id),
        )
        return True

    async def get_draft(
        self, run_id: UUID, contact_id: UUID, draft_id: UUID
    ) -> EngagementOutreachDraft | None:
        if await self._contacts.get_contact_for_run(contact_id, run_id) is None:
            raise EngagementOwnershipError(
                "Contact does not belong to the requested Contact Discovery Run"
            )
        return await self._contacts.get_draft(draft_id, contact_id)

    async def update_draft(
        self,
        run_id: UUID,
        contact_id: UUID,
        draft_id: UUID,
        data: OutreachDraftUpdate,
    ) -> EngagementOutreachDraft | None:
        async with self._session.begin():
            contact = await self._contacts.get_contact_for_run(contact_id, run_id)
            if contact is None:
                raise EngagementOwnershipError(
                    "Contact does not belong to the requested Contact Discovery Run"
                )
            draft = await self._contacts.get_draft(
                draft_id, contact_id, for_update=True
            )
            if draft is None:
                return None
            updated = await self._contacts.update_draft(draft, data)
        get_observability().event(
            "engagement_outreach_draft_updated",
            engagement_contact_id=str(contact_id),
            engagement_outreach_draft_id=str(draft_id),
        )
        return updated

    async def delete_draft(
        self, run_id: UUID, contact_id: UUID, draft_id: UUID
    ) -> bool:
        async with self._session.begin():
            if await self._contacts.get_contact_for_run(contact_id, run_id) is None:
                raise EngagementOwnershipError(
                    "Contact does not belong to the requested Contact Discovery Run"
                )
            draft = await self._contacts.get_draft(
                draft_id, contact_id, for_update=True
            )
            if draft is None:
                return False
            await self._contacts.delete_draft(draft)
        get_observability().event(
            "engagement_outreach_draft_deleted",
            engagement_contact_id=str(contact_id),
            engagement_outreach_draft_id=str(draft_id),
        )
        return True
