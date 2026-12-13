"""Run the Engagement Strategy graph with shared TaskIQ execution ownership."""

import asyncio
import logging
from collections.abc import Awaitable
from uuid import UUID

from langgraph.errors import NodeCancelledError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from virtual_company.config import get_settings
from virtual_company.repositories.workflow_execution import (
    ExecutionOwnershipLostError,
    WorkflowExecutionClaimOutcome,
    WorkflowExecutionStatus,
)
from virtual_company.task_queue.lifecycle import (
    ExecutionHeartbeat,
    claim_workflow_run,
    run_with_heartbeat,
    transition_workflow_run,
)
from virtual_company.task_queue.workflow_types import WorkflowType
from virtual_company.workflows.engagement.contact_discovery_graph import (
    create_configured_engagement_contact_discovery_workflow,
)
from virtual_company.workflows.engagement.graph import (
    create_configured_engagement_workflow,
)

logger = logging.getLogger(__name__)
_WORKFLOW = WorkflowType.ENGAGEMENT_STRATEGY
_CONTACT_DISCOVERY = WorkflowType.ENGAGEMENT_CONTACT_DISCOVERY


class EngagementStrategyWorkflowAdapter:
    async def execute(
        self,
        run_id: UUID,
        *,
        session_factory: async_sessionmaker[AsyncSession] | None,
        task_id: str | None,
    ) -> None:
        if session_factory is None:
            raise RuntimeError("Worker database session factory is unavailable")
        claim = await claim_workflow_run(session_factory, _WORKFLOW, run_id)
        if claim.outcome is not WorkflowExecutionClaimOutcome.CLAIMED:
            return
        execution_id = claim.execution_id
        if execution_id is None:
            raise RuntimeError("Claimed execution is missing its ownership token")

        context = {
            "workflow_type": _WORKFLOW.value,
            "run_id": str(run_id),
            "execution_id": str(execution_id),
            "task_id": task_id,
        }

        async def transition(status: WorkflowExecutionStatus) -> bool:
            return await transition_workflow_run(
                session_factory, _WORKFLOW, run_id, execution_id, status.value
            )

        try:
            workflow = create_configured_engagement_workflow(session_factory)
            count = await run_with_heartbeat(
                ExecutionHeartbeat(
                    session_factory=session_factory,
                    workflow_type=_WORKFLOW,
                    run_id=run_id,
                    execution_id=execution_id,
                    interval_seconds=get_settings().taskiq_heartbeat_interval_seconds,
                ),
                workflow.run(run_id, execution_id),
            )
            if not await transition(WorkflowExecutionStatus.COMPLETED):
                raise ExecutionOwnershipLostError(
                    "Engagement execution ownership was lost"
                )
        except (asyncio.CancelledError, NodeCancelledError):
            await asyncio.shield(
                _record_terminal(transition(WorkflowExecutionStatus.CANCELLED), context)
            )
            raise asyncio.CancelledError from None
        except Exception as error:  # noqa: BLE001 - report a sanitized error to TaskIQ
            await _record_terminal(transition(WorkflowExecutionStatus.FAILED), context)
            logger.error(
                "engagement_taskiq_workflow_failed",
                extra={"context": {**context, "error_type": type(error).__name__}},
            )
            raise RuntimeError("Engagement Strategy workflow failed") from None

        logger.info(
            "engagement_taskiq_workflow_completed",
            extra={"context": {**context, "strategy_count": count}},
        )


async def _record_terminal(
    transition: Awaitable[bool], context: dict[str, str | None]
) -> None:
    try:
        await transition
    except Exception as error:  # noqa: BLE001 - preserve the original worker failure
        logger.warning(
            "engagement_terminal_transition_failed",
            extra={"context": {**context, "error_type": type(error).__name__}},
        )


class EngagementContactDiscoveryWorkflowAdapter:
    async def execute(
        self,
        run_id: UUID,
        *,
        session_factory: async_sessionmaker[AsyncSession] | None,
        task_id: str | None,
    ) -> None:
        if session_factory is None:
            raise RuntimeError("Worker database session factory is unavailable")
        claim = await claim_workflow_run(session_factory, _CONTACT_DISCOVERY, run_id)
        if claim.outcome is not WorkflowExecutionClaimOutcome.CLAIMED:
            return
        execution_id = claim.execution_id
        if execution_id is None:
            raise RuntimeError("Claimed execution is missing its ownership token")
        context = {
            "workflow_type": _CONTACT_DISCOVERY.value,
            "run_id": str(run_id),
            "execution_id": str(execution_id),
            "task_id": task_id,
        }

        async def transition(status: WorkflowExecutionStatus) -> bool:
            return await transition_workflow_run(
                session_factory, _CONTACT_DISCOVERY, run_id, execution_id, status.value
            )

        try:
            workflow = create_configured_engagement_contact_discovery_workflow(
                session_factory
            )
            count = await run_with_heartbeat(
                ExecutionHeartbeat(
                    session_factory=session_factory,
                    workflow_type=_CONTACT_DISCOVERY,
                    run_id=run_id,
                    execution_id=execution_id,
                    interval_seconds=get_settings().taskiq_heartbeat_interval_seconds,
                ),
                workflow.run(run_id, execution_id),
            )
            if not await transition(WorkflowExecutionStatus.COMPLETED):
                raise ExecutionOwnershipLostError(
                    "Contact Discovery execution ownership was lost"
                )
        except (asyncio.CancelledError, NodeCancelledError):
            await asyncio.shield(
                _record_terminal(transition(WorkflowExecutionStatus.CANCELLED), context)
            )
            raise asyncio.CancelledError from None
        except Exception as error:  # noqa: BLE001 - report a sanitized error to TaskIQ
            await _record_terminal(transition(WorkflowExecutionStatus.FAILED), context)
            logger.error(
                "engagement_contact_discovery_task_failed",
                extra={"context": {**context, "error_type": type(error).__name__}},
            )
            raise RuntimeError("Engagement Contact Discovery workflow failed") from None
        logger.info(
            "engagement_contact_discovery_task_completed",
            extra={"context": {**context, "contact_count": count}},
        )
