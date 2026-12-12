"""HTTP contract tests for Engagement Strategy management routes."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from virtual_company.api.dependencies import get_engagement_service
from virtual_company.domain.engagement.contracts import EngagementConflictError
from virtual_company.main import app


class StrategyServiceStub:
    def __init__(self) -> None:
        self.engagement_id = uuid4()
        self.run_id = uuid4()
        self.strategy = self._strategy()
        self.error: Exception | None = None
        self.empty = False
        self.approved: list[tuple[UUID, UUID, UUID]] = []
        self.discarded: list[tuple[UUID, UUID, UUID]] = []
        self.deleted: list[tuple[UUID, UUID, UUID]] = []

    @staticmethod
    def _strategy():
        now = datetime.now(UTC)
        hypothesis = SimpleNamespace(id=uuid4(), statement="A supported hypothesis")
        return SimpleNamespace(
            id=uuid4(),
            engagement_target_id=uuid4(),
            status="PROPOSED",
            name="Integration partnership",
            value_proposition="Reduce integration effort",
            outreach_angle="Discuss the expansion",
            target_roles=[
                {"role": "CTO", "priority": 1, "reason": "Owns architecture"}
            ],
            reasoning="The hypothesis supports the angle.",
            hypothesis_associations=[
                SimpleNamespace(exploration_hypothesis=hypothesis)
            ],
            created_at=now,
            updated_at=now,
        )

    def _owned(self, engagement_id: UUID, run_id: UUID) -> bool:
        return (engagement_id, run_id) == (self.engagement_id, self.run_id)

    async def list_strategies_for_run(self, engagement_id: UUID, run_id: UUID):
        if not self._owned(engagement_id, run_id):
            return None
        return [] if self.empty else [self.strategy]

    async def get_strategy(self, engagement_id: UUID, run_id: UUID, strategy_id: UUID):
        if not self._owned(engagement_id, run_id) or strategy_id != self.strategy.id:
            return None
        return self.strategy

    async def approve_strategy(self, engagement_id: UUID, run_id: UUID, strategy_id: UUID):
        if self.error:
            raise self.error
        self.approved.append((engagement_id, run_id, strategy_id))
        self.strategy.status = "APPROVED"
        return self.strategy

    async def discard_strategy(self, engagement_id: UUID, run_id: UUID, strategy_id: UUID):
        if self.error:
            raise self.error
        self.discarded.append((engagement_id, run_id, strategy_id))
        self.strategy.status = "DISCARDED"
        return self.strategy

    async def delete_strategy(self, engagement_id: UUID, run_id: UUID, strategy_id: UUID):
        if self.error:
            raise self.error
        self.deleted.append((engagement_id, run_id, strategy_id))
        return self._owned(engagement_id, run_id) and strategy_id == self.strategy.id


@pytest.fixture(autouse=True)
def clear_dependency_overrides() -> None:
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def test_strategy_routes_return_complete_representation_and_apply_actions() -> None:
    service = StrategyServiceStub()
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)
    base = (
        f"/api/v1/engagements/{service.engagement_id}/runs/{service.run_id}"
        f"/strategies/{service.strategy.id}"
    )

    listed = client.get(base.rsplit("/", 1)[0])
    assert listed.status_code == 200
    assert listed.json()[0]["hypotheses"] == [
        {
            "id": str(service.strategy.hypothesis_associations[0].exploration_hypothesis.id),
            "statement": "A supported hypothesis",
        }
    ]
    assert listed.json()[0]["target_roles"][0]["role"] == "CTO"
    service.empty = True
    assert client.get(base.rsplit("/", 1)[0]).json() == []
    service.empty = False

    detailed = client.get(base)
    assert detailed.status_code == 200
    assert detailed.json()["value_proposition"] == "Reduce integration effort"
    approved = client.post(f"{base}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"
    assert service.approved == [(service.engagement_id, service.run_id, service.strategy.id)]


def test_strategy_routes_map_ownership_conflicts_and_delete_status() -> None:
    service = StrategyServiceStub()
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)
    base = (
        f"/api/v1/engagements/{service.engagement_id}/runs/{service.run_id}"
        f"/strategies/{service.strategy.id}"
    )

    assert client.get(f"{base.rsplit('/strategies/', 1)[0]}/strategies").status_code == 200
    invalid_id = base.rsplit("/", 1)[0] + "/not-a-uuid"
    assert client.get(invalid_id).status_code == 422
    correct_run_id = service.run_id
    service.run_id = uuid4()
    assert client.get(base).status_code == 404
    service.run_id = correct_run_id

    service.error = EngagementConflictError("Strategy already finalized")
    assert client.post(f"{base}/approve").status_code == 409
    assert client.post(f"{base}/discard").status_code == 409
    assert client.delete(base).status_code == 409
    service.error = None
    deleted = client.delete(base)
    assert deleted.status_code == 204
    assert deleted.content == b""


def test_strategy_routes_are_registered_in_openapi() -> None:
    paths = app.openapi()["paths"]
    base = "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies"
    strategy = f"{base}/{{strategy_id}}"
    assert set(paths[base]) == {"get"}
    assert set(paths[strategy]) == {"get", "delete"}
    assert set(paths[f"{strategy}/approve"]) == {"post"}
    assert set(paths[f"{strategy}/discard"]) == {"post"}
    assert "409" in paths[strategy]["delete"]["responses"]
