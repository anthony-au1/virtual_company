from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from virtual_company.workflows.engagement.contact_discovery_graph import (
    EngagementContactDiscoveryWorkflow,
)


@pytest.mark.asyncio
async def test_contact_discovery_graph_resolves_run_and_invokes_engine_once(monkeypatch):
    discovery_run_id, execution_id, strategy_id = uuid4(), uuid4(), uuid4()
    service = AsyncMock()
    service.discover_contacts_for_strategy.return_value = [object(), object()]

    @asynccontextmanager
    async def sessions():
        yield object()

    class Repository:
        def __init__(self, _session):
            pass

        async def get_discovery_run(self, requested_id):
            assert requested_id == discovery_run_id
            return type("Run", (), {"status": "RUNNING", "engagement_strategy_id": strategy_id})()

    monkeypatch.setattr(
        "virtual_company.workflows.engagement.contact_discovery_graph.EngagementContactRepository",
        Repository,
    )
    workflow = EngagementContactDiscoveryWorkflow(sessions, lambda _session: service)
    assert await workflow.run(discovery_run_id, execution_id) == 2
    service.discover_contacts_for_strategy.assert_awaited_once_with(
        strategy_id, discovery_run_id, execution_id=execution_id
    )


@pytest.mark.asyncio
async def test_contact_discovery_graph_accepts_zero_contacts(monkeypatch):
    discovery_run_id, execution_id, strategy_id = uuid4(), uuid4(), uuid4()
    service = AsyncMock()
    service.discover_contacts_for_strategy.return_value = []

    @asynccontextmanager
    async def sessions():
        yield object()

    class Repository:
        def __init__(self, _session):
            pass

        async def get_discovery_run(self, _run_id):
            return type("Run", (), {"status": "RUNNING", "engagement_strategy_id": strategy_id})()

    monkeypatch.setattr(
        "virtual_company.workflows.engagement.contact_discovery_graph.EngagementContactRepository",
        Repository,
    )
    workflow = EngagementContactDiscoveryWorkflow(sessions, lambda _session: service)
    assert await workflow.run(discovery_run_id, execution_id) == 0
    service.discover_contacts_for_strategy.assert_awaited_once()
