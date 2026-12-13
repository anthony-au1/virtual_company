from uuid import uuid4

import pytest

from virtual_company.repositories.workflow_execution import (
    WorkflowExecutionClaimOutcome,
    WorkflowExecutionClaimResult,
)
from virtual_company.task_queue.adapters.engagement import (
    EngagementContactDiscoveryWorkflowAdapter,
)


@pytest.mark.asyncio
async def test_contact_discovery_adapter_completes_zero_contact_result(monkeypatch):
    run_id, execution_id = uuid4(), uuid4()
    events = []

    async def claim(*_args):
        return WorkflowExecutionClaimResult(
            WorkflowExecutionClaimOutcome.CLAIMED, execution_id
        )

    async def supervise(_heartbeat, operation):
        return await operation

    async def transition(_sessions, _workflow, _run, _execution, status):
        events.append(status)
        return True

    class Workflow:
        async def run(self, requested_run, requested_execution):
            assert requested_run == run_id
            assert requested_execution == execution_id
            return 0

    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.claim_workflow_run", claim
    )
    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.run_with_heartbeat", supervise
    )
    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.transition_workflow_run",
        transition,
    )
    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.create_configured_engagement_contact_discovery_workflow",
        lambda _sessions: Workflow(),
    )
    await EngagementContactDiscoveryWorkflowAdapter().execute(
        run_id, session_factory=object(), task_id="zero-result"
    )
    assert events == ["COMPLETED"]


@pytest.mark.asyncio
async def test_contact_discovery_adapter_fails_provider_error_safely(monkeypatch):
    run_id, execution_id = uuid4(), uuid4()
    events = []

    async def claim(*_args):
        return WorkflowExecutionClaimResult(
            WorkflowExecutionClaimOutcome.CLAIMED, execution_id
        )

    async def supervise(_heartbeat, operation):
        return await operation

    async def transition(_sessions, _workflow, _run, _execution, status):
        events.append(status)
        return True

    class Workflow:
        async def run(self, *_args):
            raise ValueError("private provider details")

    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.claim_workflow_run", claim
    )
    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.run_with_heartbeat", supervise
    )
    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.transition_workflow_run",
        transition,
    )
    monkeypatch.setattr(
        "virtual_company.task_queue.adapters.engagement.create_configured_engagement_contact_discovery_workflow",
        lambda _sessions: Workflow(),
    )
    with pytest.raises(RuntimeError, match="Contact Discovery workflow failed") as error:
        await EngagementContactDiscoveryWorkflowAdapter().execute(
            run_id, session_factory=object(), task_id=None
        )
    assert "private provider details" not in str(error.value)
    assert events == ["FAILED"]
