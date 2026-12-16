"""Publish workflow tasks and classify broker outcome certainty."""

from __future__ import annotations

from uuid import UUID

from virtual_company.task_queue.workflow_types import WorkflowType


class WorkflowTaskPublicationError(RuntimeError):
    """A publish failed with known or unknown delivery outcome."""

    def __init__(self, *, outcome_unknown: bool) -> None:
        self.outcome_unknown = outcome_unknown
        super().__init__(
            "Execution publish outcome is unknown"
            if outcome_unknown
            else "Execution could not be scheduled"
        )


async def publish_workflow_task(workflow_type: WorkflowType, run_id: UUID) -> None:
    """Publish one committed business Run through the shared TaskIQ task."""
    from redis.exceptions import ResponseError
    from taskiq import SendTaskError

    from virtual_company.task_queue.tasks import execute_workflow

    try:
        await execute_workflow.kiq(workflow_type.value, str(run_id))
    except Exception as error:  # noqa: BLE001 - classify delivery certainty
        definitive = isinstance(error, SendTaskError) and isinstance(
            error.__cause__, ResponseError
        )
        raise WorkflowTaskPublicationError(outcome_unknown=not definitive) from None
