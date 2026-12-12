"""HTTP contract tests for Engagement Run management endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from virtual_company.api.dependencies import get_engagement_service
from virtual_company.db.models import EngagementRun
from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
)
from virtual_company.domain.engagement.dtos import EngagementRunCreate
from virtual_company.main import app


class EngagementRunServiceStub:
    """Service double for checking endpoint ownership and DTO behavior."""

    def __init__(self, campaign_id: UUID, runs: list[EngagementRun] | None = None):
        self.campaign_id = campaign_id
        self.runs = {run.id: run for run in runs or []}
        self.target_id = uuid4()
        self.create_data: EngagementRunCreate | None = None
        self.create_error: Exception | None = None
        self.delete_error: Exception | None = None

    async def create_run(self, data: EngagementRunCreate) -> object:
        self.create_data = data
        if self.create_error:
            raise self.create_error
        run = engagement_run(data.engagement_id, max_strategies=data.max_strategies)
        self.runs[run.id] = run
        target = SimpleNamespace(
            id=self.target_id,
            exploration_company_id=data.targets[0].exploration_company_id,
        )
        return SimpleNamespace(run=run, targets=[target])

    async def get_run(
        self, engagement_id: UUID, run_id: UUID
    ) -> EngagementRun | None:
        run = self.runs.get(run_id)
        if run is None or run.engagement_id != engagement_id:
            return None
        return run

    async def list_runs(self, engagement_id: UUID) -> list[EngagementRun]:
        if engagement_id != self.campaign_id:
            raise EngagementNotFoundError("Engagement not found")
        return sorted(
            (run for run in self.runs.values() if run.engagement_id == engagement_id),
            key=lambda run: run.created_at,
            reverse=True,
        )

    async def delete_run(self, engagement_id: UUID, run_id: UUID) -> bool:
        if engagement_id != self.campaign_id:
            raise EngagementNotFoundError("Engagement not found")
        if self.delete_error:
            raise self.delete_error
        run = self.runs.get(run_id)
        if run is None or run.engagement_id != engagement_id:
            return False
        del self.runs[run_id]
        return True


@pytest.fixture(autouse=True)
def clear_dependency_overrides() -> None:
    """Avoid leaking FastAPI dependency overrides between tests."""
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def engagement_run(
    engagement_id: UUID, *, max_strategies: int = 5
) -> EngagementRun:
    now = datetime.now(UTC)
    return EngagementRun(
        id=uuid4(),
        engagement_id=engagement_id,
        max_strategies=max_strategies,
        status="QUEUED",
        error_message=None,
        created_at=now,
        started_at=None,
        completed_at=None,
        updated_at=now,
    )


def test_create_run_preserves_omitted_limit_and_does_not_enqueue_execution() -> None:
    engagement_id = uuid4()
    service = EngagementRunServiceStub(engagement_id)
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)
    exploration_company_id = uuid4()

    response = client.post(
        f"/api/v1/engagements/{engagement_id}/runs",
        json={"targets": [{"exploration_company_id": str(exploration_company_id)}]},
    )

    assert response.status_code == 201
    assert response.json()["engagement_id"] == str(engagement_id)
    assert response.json()["max_strategies"] == 5
    assert response.json()["status"] == "QUEUED"
    assert response.json()["started_at"] is None
    assert response.json()["completed_at"] is None
    assert response.json()["targets"] == [{
        "id": str(service.target_id),
        "exploration_company_id": str(exploration_company_id),
    }]
    assert "target_id" not in response.json()
    assert service.create_data is not None
    assert service.create_data.engagement_id == engagement_id
    assert service.create_data.max_strategies == 5
    assert "max_strategies" not in service.create_data.model_fields_set


@pytest.mark.parametrize("max_strategies", [1, 3, 10])
def test_create_run_passes_explicit_strategy_limit(max_strategies: int) -> None:
    engagement_id = uuid4()
    service = EngagementRunServiceStub(engagement_id)
    app.dependency_overrides[get_engagement_service] = lambda: service

    response = TestClient(app).post(
        f"/api/v1/engagements/{engagement_id}/runs",
        json={
            "targets": [{"exploration_company_id": str(uuid4())}],
            "max_strategies": max_strategies,
        },
    )

    assert response.status_code == 201
    assert response.json()["max_strategies"] == max_strategies
    assert service.create_data is not None
    assert service.create_data.max_strategies == max_strategies
    assert "max_strategies" in service.create_data.model_fields_set


@pytest.mark.parametrize("max_strategies", [0, 11, True, "3"])
def test_create_run_rejects_invalid_strategy_limits(max_strategies: object) -> None:
    engagement_id = uuid4()
    service = EngagementRunServiceStub(engagement_id)
    app.dependency_overrides[get_engagement_service] = lambda: service

    response = TestClient(app).post(
        f"/api/v1/engagements/{engagement_id}/runs",
        json={
            "targets": [{"exploration_company_id": str(uuid4())}],
            "max_strategies": max_strategies,
        },
    )

    assert response.status_code == 422
    assert service.create_data is None


def test_create_run_maps_missing_campaign_and_invalid_provenance() -> None:
    engagement_id = uuid4()
    service = EngagementRunServiceStub(engagement_id)
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)
    payload = {"targets": [{"exploration_company_id": str(uuid4())}]}

    service.create_error = EngagementNotFoundError("Engagement not found")
    missing_campaign = client.post(
        f"/api/v1/engagements/{engagement_id}/runs", json=payload
    )
    assert missing_campaign.status_code == 404

    service.create_error = EngagementOwnershipError(
        "Exploration company observation belongs to another Exploration"
    )
    invalid_provenance = client.post(
        f"/api/v1/engagements/{engagement_id}/runs", json=payload
    )
    assert invalid_provenance.status_code == 422


def test_create_run_rejects_invalid_payload_and_path_uuid() -> None:
    service = EngagementRunServiceStub(uuid4())
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)

    invalid_payload = client.post(
        f"/api/v1/engagements/{service.campaign_id}/runs",
        json={"targets": [{"exploration_company_id": "invalid"}]},
    )
    assert invalid_payload.status_code == 422

    unknown_field = client.post(
        f"/api/v1/engagements/{service.campaign_id}/runs",
        json={"targets": [{"exploration_company_id": str(uuid4())}], "status": "RUNNING"},
    )
    assert unknown_field.status_code == 422

    invalid_path = client.post(
        "/api/v1/engagements/not-a-uuid/runs",
        json={"targets": [{"exploration_company_id": str(uuid4())}]},
    )
    assert invalid_path.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"targets": []},
        {"targets": [{"exploration_company_id": str(uuid4())}] * 2},
        {"exploration_company_id": str(uuid4())},
        {"targets": [{}]},
        {"targets": [{"exploration_company_id": "invalid"}]},
        {"targets": [{"exploration_company_id": str(uuid4()), "hypothesis_ids": ["invalid"]}]},
        {"targets": [{"exploration_company_id": str(uuid4())}], "exploration_id": str(uuid4())},
    ],
)
def test_create_run_rejects_invalid_target_collection(payload: dict[str, object]) -> None:
    service = EngagementRunServiceStub(uuid4())
    app.dependency_overrides[get_engagement_service] = lambda: service

    response = TestClient(app).post(
        f"/api/v1/engagements/{service.campaign_id}/runs", json=payload
    )

    assert response.status_code == 422
    assert service.create_data is None


def test_create_run_rejects_duplicate_target_hypotheses() -> None:
    service = EngagementRunServiceStub(uuid4())
    app.dependency_overrides[get_engagement_service] = lambda: service
    hypothesis_id = str(uuid4())

    response = TestClient(app).post(
        f"/api/v1/engagements/{service.campaign_id}/runs",
        json={
            "targets": [{
                "exploration_company_id": str(uuid4()),
                "hypothesis_ids": [hypothesis_id, hypothesis_id],
            }]
        },
    )

    assert response.status_code == 422
    assert service.create_data is None


def test_get_and_list_runs_enforce_campaign_ownership_and_empty_behavior() -> None:
    engagement_id, other_engagement_id = uuid4(), uuid4()
    run = engagement_run(engagement_id)
    other_run = engagement_run(other_engagement_id)
    service = EngagementRunServiceStub(engagement_id, [run, other_run])
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)

    retrieved = client.get(
        f"/api/v1/engagements/{engagement_id}/runs/{run.id}"
    )
    assert retrieved.status_code == 200
    assert retrieved.json()["id"] == str(run.id)
    assert retrieved.json()["max_strategies"] == 5

    assert client.get(
        f"/api/v1/engagements/{engagement_id}/runs/{other_run.id}"
    ).status_code == 404
    assert client.get(
        f"/api/v1/engagements/{engagement_id}/runs/{uuid4()}"
    ).status_code == 404

    listed = client.get(f"/api/v1/engagements/{engagement_id}/runs")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [str(run.id)]

    service.runs.clear()
    assert client.get(f"/api/v1/engagements/{engagement_id}/runs").json() == []
    assert client.get(f"/api/v1/engagements/{uuid4()}/runs").status_code == 404


def test_delete_run_maps_success_missing_and_lifecycle_conflict() -> None:
    engagement_id = uuid4()
    run = engagement_run(engagement_id)
    service = EngagementRunServiceStub(engagement_id, [run])
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)
    path = f"/api/v1/engagements/{engagement_id}/runs/{run.id}"

    deleted = client.delete(path)
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.delete(path).status_code == 404

    service.runs[run.id] = run
    service.delete_error = EngagementConflictError(
        "Engagement Run cannot be deleted while Strategies exist"
    )
    conflict = client.delete(path)
    assert conflict.status_code == 409
    assert run.id in service.runs


def test_run_endpoints_are_registered_in_openapi_without_execution_route() -> None:
    paths = app.openapi()["paths"]
    collection_path = "/api/v1/engagements/{engagement_id}/runs"
    item_path = "/api/v1/engagements/{engagement_id}/runs/{run_id}"

    assert set(paths[collection_path]) == {"get", "post"}
    assert set(paths[item_path]) == {"get", "delete"}
    assert "404" in paths[collection_path]["get"]["responses"]
    schema_ref = paths[collection_path]["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    schema_name = schema_ref.rsplit("/", maxsplit=1)[-1]
    schema = app.openapi()["components"]["schemas"][schema_name]
    assert "targets" in schema["required"]
    assert "exploration_company_id" not in schema["properties"]
    assert "404" in paths[item_path]["get"]["responses"]
    assert "409" in paths[item_path]["delete"]["responses"]
    assert not any(
        path.startswith("/api/v1/engagements/") and path.endswith("/execute")
        for path in paths
    )
