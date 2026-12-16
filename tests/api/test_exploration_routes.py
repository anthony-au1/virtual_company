"""HTTP contract tests for Exploration and read-only Obligation endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from virtual_company.api.dependencies import get_exploration_service
from virtual_company.db.models import Exploration, ExplorationObligation
from virtual_company.main import app
from virtual_company.repositories.dtos import ExplorationUpdate
from virtual_company.services.exploration import (
    ExplorationGenerationConflictError,
    ExplorationObligationGenerationError,
)


def test_engagement_eligible_run_and_company_collections_return_paginated_projections():
    exploration_id, run_id = uuid4(), uuid4()
    now = datetime.now(UTC)

    class EligibleService(ExplorationServiceStub):
        async def list_runs(
            self, requested_id, limit, offset, *, eligible_for_engagement
        ):
            assert requested_id == exploration_id
            assert eligible_for_engagement is True
            assert (limit, offset) == (10, 20)
            run = SimpleNamespace(
                id=run_id,
                exploration_id=exploration_id,
                status="COMPLETED",
                research_run_id=uuid4(),
                created_at=now,
                started_at=now,
                completed_at=now,
                campaign_name="Source Campaign",
                selected_company_count=3,
            )
            return SimpleNamespace(items=[run], total=21, limit=limit, offset=offset)

        async def list_run_companies(
            self,
            requested_exploration_id,
            requested_run_id,
            *,
            eligible_for_engagement=False,
            limit=50,
            offset=0,
        ):
            assert (requested_exploration_id, requested_run_id) == (
                exploration_id,
                run_id,
            )
            assert eligible_for_engagement is True
            assert (limit, offset) == (10, 20)
            company = SimpleNamespace(
                id=uuid4(),
                name="Eligible Co",
                website=None,
                domain="eligible.example",
            )
            link = SimpleNamespace(id=uuid4())
            return SimpleNamespace(
                items=[
                    SimpleNamespace(
                        id=link.id,
                        company_id=company.id,
                        name=company.name,
                        website=company.website,
                        domain=company.domain,
                        selectable_hypothesis_count=2,
                    )
                ],
                total=11,
                limit=limit,
                offset=offset,
            )

    service = EligibleService()
    app.dependency_overrides[get_exploration_service] = lambda: service
    try:
        client = TestClient(app)
        runs = client.get(
            f"/api/v1/explorations/{exploration_id}/runs",
            params={"eligible_for_engagement": "true", "limit": 10, "offset": 20},
        )
        companies = client.get(
            f"/api/v1/explorations/{exploration_id}/runs/{run_id}/companies",
            params={"eligible_for_engagement": "true", "limit": 10, "offset": 20},
        )
    finally:
        app.dependency_overrides.clear()

    assert runs.status_code == 200
    assert runs.json()["total"] == 21
    assert runs.json()["items"][0]["selected_company_count"] == 3
    assert companies.status_code == 200
    assert companies.json()["total"] == 11
    assert companies.json()["items"][0]["selectable_hypothesis_count"] == 2


class ExplorationServiceStub:
    """Small stateful service double that lets route tests verify stored results."""

    def __init__(self) -> None:
        self.explorations: dict[UUID, Exploration] = {}
        self.obligations: dict[UUID, ExplorationObligation] = {}
        self.runs: set[UUID] = set()

    async def create(
        self, name: str, business_context: str, max_obligations: int = 10
    ) -> Exploration:
        now = datetime.now(UTC)
        item = Exploration(
            id=uuid4(),
            name=name,
            business_context=business_context,
            max_obligations=max_obligations,
            created_at=now,
            updated_at=now,
        )
        self.explorations[item.id] = item
        return item

    async def get_by_id(self, exploration_id: UUID) -> Exploration | None:
        return self.explorations.get(exploration_id)

    async def list(self, limit=50, offset=0, eligible_for_engagement=False):
        rows = list(self.explorations.values())
        return rows[offset : offset + limit], len(rows)

    async def update(
        self, exploration_id: UUID, data: ExplorationUpdate
    ) -> Exploration | None:
        item = self.explorations.get(exploration_id)
        if item is not None:
            if "name" in data.model_fields_set:
                item.name = data.name  # type: ignore[assignment]
            if "business_context" in data.model_fields_set:
                item.business_context = data.business_context  # type: ignore[assignment]
            if "max_obligations" in data.model_fields_set:
                item.max_obligations = data.max_obligations  # type: ignore[assignment]
        return item

    async def list_obligations(
        self, exploration_id: UUID
    ) -> list[ExplorationObligation] | None:
        if exploration_id not in self.explorations:
            return None
        return [
            item
            for item in self.obligations.values()
            if item.exploration_id == exploration_id
        ]

    async def list_runs(
        self, exploration_id, limit=50, offset=0, *, eligible_for_engagement=False
    ):
        if exploration_id not in self.explorations:
            return None
        return SimpleNamespace(items=[], total=0, limit=limit, offset=offset)

    async def delete(self, exploration_id: UUID) -> bool:
        item = self.explorations.get(exploration_id)
        if item is None:
            return False
        if exploration_id in self.runs:
            raise ExplorationGenerationConflictError(
                "This Exploration cannot be deleted because it has already been run."
            )
        del self.explorations[exploration_id]
        self.obligations = {
            key: value
            for key, value in self.obligations.items()
            if value.exploration_id != exploration_id
        }
        return True


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def test_exploration_lifecycle_and_restricted_fields() -> None:
    service = ExplorationServiceStub()
    app.dependency_overrides[get_exploration_service] = lambda: service
    client = TestClient(app)

    created = client.post(
        "/api/v1/explorations",
        json={
            "name": "Payment provider fit",
            "business_context": "Assess payment-provider fit",
        },
    )
    assert created.status_code == 201
    exploration = created.json()
    exploration_id = exploration["id"]
    assert "status" not in exploration
    assert exploration["name"] == "Payment provider fit"
    assert exploration["max_obligations"] == 10
    assert client.get(f"/api/v1/explorations/{exploration_id}").json() == exploration
    assert [
        item["id"] for item in client.get("/api/v1/explorations").json()["items"]
    ] == [exploration_id]
    minimum = client.post(
        "/api/v1/explorations",
        json={
            "name": "Minimum boundary",
            "business_context": "Minimum boundary",
            "max_obligations": 1,
        },
    )
    maximum = client.post(
        "/api/v1/explorations",
        json={
            "name": "Maximum boundary",
            "business_context": "Maximum boundary",
            "max_obligations": 20,
        },
    )
    assert minimum.status_code == maximum.status_code == 201
    assert minimum.json()["max_obligations"] == 1
    assert maximum.json()["max_obligations"] == 20

    updated = client.patch(
        f"/api/v1/explorations/{exploration_id}",
        json={
            "name": "Regional payment fit",
            "business_context": "Assess regional fit",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Regional payment fit"
    assert updated.json()["business_context"] == "Assess regional fit"
    assert updated.json()["max_obligations"] == 10
    assert (
        service.explorations[UUID(exploration_id)].business_context
        == "Assess regional fit"
    )

    updated = client.patch(
        f"/api/v1/explorations/{exploration_id}", json={"max_obligations": 15}
    )
    assert updated.status_code == 200
    assert updated.json()["business_context"] == "Assess regional fit"
    assert updated.json()["max_obligations"] == 15
    updated = client.patch(
        f"/api/v1/explorations/{exploration_id}",
        json={"business_context": "Both changed", "max_obligations": 1},
    )
    assert updated.json()["business_context"] == "Both changed"
    assert updated.json()["max_obligations"] == 1

    assert (
        client.post(
            "/api/v1/explorations",
            json={"name": "Context", "business_context": None},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/explorations",
            json={"name": "Context", "business_context": "context", "id": str(uuid4())},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/explorations/{exploration_id}", json={"business_context": None}
        ).status_code
        == 422
    )
    for invalid in (0, 21, None):
        assert (
            client.post(
                "/api/v1/explorations",
                json={
                    "name": "Context",
                    "business_context": "context",
                    "max_obligations": invalid,
                },
            ).status_code
            == 422
        )
        assert (
            client.patch(
                f"/api/v1/explorations/{exploration_id}",
                json={"max_obligations": invalid},
            ).status_code
            == 422
        )
    assert (
        client.post(
            "/api/v1/explorations", json={"business_context": "context"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/explorations",
            json={"name": "x" * 256, "business_context": "context"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/explorations/{exploration_id}", json={"name": None}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/explorations/{exploration_id}", json={"name": "x" * 256}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/explorations/{exploration_id}", json={"status": "RUNNING"}
        ).status_code
        == 422
    )
    assert client.get(f"/api/v1/explorations/{uuid4()}").status_code == 404


def test_obligations_are_readable_but_not_user_managed() -> None:
    service = ExplorationServiceStub()
    app.dependency_overrides[get_exploration_service] = lambda: service
    client = TestClient(app)
    exploration = client.post(
        "/api/v1/explorations",
        json={"name": "Assess fit", "business_context": "Assess fit"},
    ).json()
    exploration_id = UUID(exploration["id"])
    obligation = ExplorationObligation(
        id=uuid4(),
        exploration_id=exploration_id,
        description="System-derived research question",
        created_at=datetime.now(UTC),
    )
    service.obligations[obligation.id] = obligation

    path = f"/api/v1/explorations/{exploration_id}/obligations"
    listed = client.get(path)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == str(obligation.id)
    assert listed.json()[0]["exploration_id"] == str(exploration_id)
    assert listed.json()[0]["description"] == obligation.description
    assert client.get(f"/api/v1/explorations/{uuid4()}/obligations").status_code == 404

    # Collection path remains registered for GET, so unsupported POST is 405.
    assert client.post(path, json={"description": "manual create"}).status_code == 405
    item_path = f"{path}/{obligation.id}"
    assert (
        client.patch(item_path, json={"description": "manual update"}).status_code
        == 404
    )
    assert (
        client.put(item_path, json={"description": "manual replace"}).status_code == 404
    )
    assert client.delete(item_path).status_code == 404


def test_generation_failures_and_post_run_mutation_use_safe_http_errors() -> None:
    class FailureService(ExplorationServiceStub):
        async def create(
            self, name: str, business_context: str, max_obligations: int = 10
        ):
            raise ExplorationObligationGenerationError("private provider detail")

        async def update(self, exploration_id: UUID, data: ExplorationUpdate):
            raise ExplorationGenerationConflictError("inputs are immutable")

    app.dependency_overrides[get_exploration_service] = lambda: FailureService()
    client = TestClient(app)

    created = client.post(
        "/api/v1/explorations",
        json={"name": "Context", "business_context": "context"},
    )
    assert created.status_code == 503
    assert created.json()["detail"] == "Obligation generation failed"
    assert "private provider detail" not in created.text

    updated = client.patch(
        f"/api/v1/explorations/{uuid4()}",
        json={"name": "Changed", "business_context": "changed"},
    )
    assert updated.status_code == 409
    assert updated.json()["detail"] == "inputs are immutable"


def test_delete_route_status_and_lifecycle_conflict() -> None:
    service = ExplorationServiceStub()
    app.dependency_overrides[get_exploration_service] = lambda: service
    client = TestClient(app)
    exploration = client.post(
        "/api/v1/explorations", json={"name": "Context", "business_context": "context"}
    ).json()
    exploration_id = UUID(exploration["id"])

    assert client.delete(f"/api/v1/explorations/{exploration_id}").status_code == 204
    assert client.get(f"/api/v1/explorations/{exploration_id}").status_code == 404
    assert client.delete(f"/api/v1/explorations/{exploration_id}").status_code == 404

    another = client.post(
        "/api/v1/explorations",
        json={"name": "Another context", "business_context": "context"},
    ).json()
    another_id = UUID(another["id"])
    service.runs.add(another_id)
    response = client.delete(f"/api/v1/explorations/{another_id}")
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This Exploration cannot be deleted because it has already been run."
    )
    assert client.get(f"/api/v1/explorations/{another_id}").status_code == 200


def test_exploration_openapi_excludes_obligation_write_operations() -> None:
    schema = app.openapi()
    paths = schema["paths"]
    assert "/api/v1/explorations" in paths
    assert "/api/v1/explorations/{exploration_id}" in paths
    assert paths["/api/v1/explorations/{exploration_id}"]["delete"][
        "responses"
    ].keys() >= {
        "204",
        "404",
        "409",
    }
    assert "/api/v1/explorations/{exploration_id}/obligations" in paths
    assert set(paths["/api/v1/explorations/{exploration_id}/obligations"]) == {"get"}
    assert (
        "/api/v1/explorations/{exploration_id}/obligations/{obligation_id}" not in paths
    )
    schemas = schema["components"]["schemas"]
    create_schema = schemas["ExplorationCreateRequest"]
    assert "name" in create_schema["required"]
    assert create_schema["properties"]["name"]["maxLength"] == 255
    create_field = create_schema["properties"]["max_obligations"]
    assert create_field["type"] == "integer"
    assert create_field["default"] == 10
    assert create_field["minimum"] == 1
    assert create_field["maximum"] == 20
    update_field = schemas["ExplorationUpdateRequest"]["properties"]["max_obligations"]
    update_name_field = schemas["ExplorationUpdateRequest"]["properties"]["name"]
    update_name_string_schema = next(
        item for item in update_name_field["anyOf"] if item.get("type") == "string"
    )
    assert update_name_string_schema["maxLength"] == 255
    assert "name" not in schemas["ExplorationUpdateRequest"].get("required", [])
    update_integer_schema = next(
        item for item in update_field["anyOf"] if item.get("type") == "integer"
    )
    assert update_integer_schema["minimum"] == 1
    assert update_integer_schema["maximum"] == 20
    assert "max_obligations" not in schemas["ExplorationUpdateRequest"].get(
        "required", []
    )
    assert schemas["ExplorationResponse"]["properties"]["name"]["type"] == "string"
    assert (
        schemas["ExplorationResponse"]["properties"]["max_obligations"]["type"]
        == "integer"
    )
    assert "ExplorationObligationCreateRequest" not in schema["components"]["schemas"]
    assert "ExplorationObligationUpdateRequest" not in schema["components"]["schemas"]
