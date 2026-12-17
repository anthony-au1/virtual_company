"""HTTP contract tests for Engagement Campaign endpoints."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from virtual_company.api.dependencies import get_engagement_service
from virtual_company.api.exception_handlers import (
    contact_discovery_target_roles_required_handler,
)
from virtual_company.db.models import Engagement
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    EngagementCampaignProjection,
    EngagementCreate,
    EngagementUpdate,
)
from virtual_company.main import app


class EngagementServiceStub:
    """Small service double for verifying HTTP mapping and DTO conversion."""

    def __init__(self, campaign: Engagement | None) -> None:
        self.campaign = campaign
        self.create_data: EngagementCreate | None = None
        self.update_data: EngagementUpdate | None = None
        self.listed_exploration_id: UUID | None = None
        self.create_error: Exception | None = None
        self.update_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.delete_result = campaign is not None

    def projection(self):
        if self.campaign is None:
            return None
        return EngagementCampaignProjection(
            id=self.campaign.id,
            name=self.campaign.name,
            description=self.campaign.description,
            exploration_id=self.campaign.exploration_id,
            exploration_name="Exploration",
            run_count=2,
            created_at=self.campaign.created_at,
            updated_at=self.campaign.updated_at,
        )

    async def create_campaign(self, data: EngagementCreate):
        self.create_data = data
        if self.create_error:
            raise self.create_error
        return self.projection()

    async def get_campaign_summary(self, engagement_id: UUID):
        if self.campaign is None or self.campaign.id != engagement_id:
            return None
        return self.projection()

    async def list_campaigns(self, exploration_id, limit, offset):
        self.listed_exploration_id = exploration_id
        items = (
            []
            if self.campaign is None
            or (exploration_id and self.campaign.exploration_id != exploration_id)
            else [self.projection()]
        )
        return SimpleNamespace(
            items=items, total=len(items), limit=limit, offset=offset
        )

    async def get_by_id(self, engagement_id: UUID) -> Engagement | None:
        if self.campaign is not None and self.campaign.id == engagement_id:
            return self.campaign
        return None

    async def list_by_exploration_id(self, exploration_id: UUID) -> list[Engagement]:
        self.listed_exploration_id = exploration_id
        if self.campaign is not None and self.campaign.exploration_id == exploration_id:
            return [self.campaign]
        return []

    async def update_campaign(
        self, engagement_id: UUID, data: EngagementUpdate
    ) -> EngagementCampaignProjection | None:
        self.update_data = data
        if self.update_error:
            raise self.update_error
        if self.campaign is None or self.campaign.id != engagement_id:
            return None
        return self.projection()

    async def delete(self, engagement_id: UUID) -> bool:
        if self.delete_error:
            raise self.delete_error
        return (
            self.delete_result
            and self.campaign is not None
            and (self.campaign.id == engagement_id)
        )


@pytest.fixture(autouse=True)
def clear_dependency_overrides() -> None:
    """Avoid leaking FastAPI dependency overrides between tests."""
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def engagement_campaign() -> Engagement:
    now = datetime.now(UTC)
    return Engagement(
        id=uuid4(),
        name="APAC expansion",
        description="Evidence-led outreach",
        exploration_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


def test_campaign_crud_and_exploration_filter_follow_existing_api_conventions() -> None:
    campaign = engagement_campaign()
    service = EngagementServiceStub(campaign)
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)

    created = client.post(
        "/api/v1/engagements",
        json={
            "name": campaign.name,
            "description": campaign.description,
            "exploration_id": str(campaign.exploration_id),
        },
    )
    assert created.status_code == 201
    assert created.json() == {
        "id": str(campaign.id),
        "name": campaign.name,
        "description": campaign.description,
        "exploration_id": str(campaign.exploration_id),
        "created_at": campaign.created_at.isoformat().replace("+00:00", "Z"),
        "updated_at": campaign.updated_at.isoformat().replace("+00:00", "Z"),
        "exploration": {"id": str(campaign.exploration_id), "name": "Exploration"},
        "run_count": 2,
    }
    assert service.create_data == EngagementCreate(
        name=campaign.name,
        description=campaign.description,
        exploration_id=campaign.exploration_id,
    )

    listed = client.get(
        "/api/v1/engagements", params={"exploration_id": campaign.exploration_id}
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [str(campaign.id)]
    assert service.listed_exploration_id == campaign.exploration_id

    retrieved = client.get(f"/api/v1/engagements/{campaign.id}")
    assert retrieved.status_code == 200
    assert retrieved.json()["name"] == campaign.name

    updated = client.patch(
        f"/api/v1/engagements/{campaign.id}", json={"description": "Updated"}
    )
    assert updated.status_code == 200
    assert service.update_data is not None
    assert service.update_data.description == "Updated"
    assert service.update_data.model_fields_set == {"description"}

    deleted = client.delete(f"/api/v1/engagements/{campaign.id}")
    assert deleted.status_code == 204
    assert deleted.content == b""


def test_campaign_routes_map_missing_resources_and_business_conflicts() -> None:
    campaign = engagement_campaign()
    service = EngagementServiceStub(campaign)
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)

    assert client.get(f"/api/v1/engagements/{uuid4()}").status_code == 404
    missing_id = uuid4()
    assert (
        client.patch(
            f"/api/v1/engagements/{missing_id}", json={"name": "Missing"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/engagements/{missing_id}").status_code == 404

    service.create_error = EngagementNotFoundError("Exploration not found")
    create_response = client.post(
        "/api/v1/engagements",
        json={"name": "New", "exploration_id": str(uuid4())},
    )
    assert create_response.status_code == 404
    assert create_response.json() == {"detail": "Exploration not found"}

    service.create_error = None
    service.create_error = EngagementValidationError(
        "Exploration Campaign is not eligible for Engagement"
    )
    ineligible = client.post(
        "/api/v1/engagements",
        json={"name": "New", "exploration_id": str(uuid4())},
    )
    assert ineligible.status_code == 422
    service.create_error = None
    service.update_error = EngagementNotFoundError("Exploration not found")
    missing_exploration = client.patch(
        f"/api/v1/engagements/{campaign.id}",
        json={"exploration_id": str(uuid4())},
    )
    assert missing_exploration.status_code == 404
    assert missing_exploration.json() == {"detail": "Exploration not found"}

    service.update_error = EngagementValidationError("Invalid Campaign update")
    invalid_update = client.patch(
        f"/api/v1/engagements/{campaign.id}", json={"name": "Bad"}
    )
    assert invalid_update.status_code == 422

    service.update_error = EngagementConflictError(
        "The parent Exploration cannot change while Engagement Runs exist"
    )
    update_response = client.patch(
        f"/api/v1/engagements/{campaign.id}",
        json={"exploration_id": str(uuid4())},
    )
    assert update_response.status_code == 409
    assert "Runs exist" in update_response.json()["detail"]

    service.delete_error = EngagementConflictError(
        "Engagement cannot be deleted while Engagement Runs exist"
    )
    delete_response = client.delete(f"/api/v1/engagements/{campaign.id}")
    assert delete_response.status_code == 409


def test_campaign_routes_reject_invalid_or_unsupported_request_fields() -> None:
    service = EngagementServiceStub(engagement_campaign())
    app.dependency_overrides[get_engagement_service] = lambda: service
    client = TestClient(app)

    invalid_create = client.post(
        "/api/v1/engagements",
        json={
            "name": "Campaign",
            "exploration_id": str(uuid4()),
            "status": "DRAFT",
        },
    )
    assert invalid_create.status_code == 422

    missing_filter = client.get("/api/v1/engagements")
    assert missing_filter.status_code == 200

    null_name = client.patch(
        f"/api/v1/engagements/{service.campaign.id}", json={"name": None}
    )
    assert null_name.status_code == 422

    unsupported_patch = client.patch(
        f"/api/v1/engagements/{service.campaign.id}",
        json={"created_at": datetime.now(UTC).isoformat()},
    )
    assert unsupported_patch.status_code == 422
    assert service.update_data is None


def test_engagement_campaign_routes_are_registered_in_openapi() -> None:
    paths = app.openapi()["paths"]
    collection = paths["/api/v1/engagements"]
    item = paths["/api/v1/engagements/{engagement_id}"]

    assert set(collection) == {"get", "post"}
    assert set(item) == {"get", "patch", "delete"}
    assert "404" in item["get"]["responses"]
    assert "exploration_id" in {
        parameter["name"]
        for parameter in collection["get"]["parameters"]
        if parameter["in"] == "query"
    }
    assert "limit" in {
        parameter["name"]
        for parameter in collection["get"]["parameters"]
        if parameter["in"] == "query"
    }
    assert "409" in item["patch"]["responses"]
    assert "409" in item["delete"]["responses"]


def test_engagement_openapi_retains_all_24_rest_operations() -> None:
    paths = app.openapi()["paths"]
    expected_operations = {
        ("/api/v1/engagements", "post"),
        ("/api/v1/engagements", "get"),
        ("/api/v1/engagements/{engagement_id}", "get"),
        ("/api/v1/engagements/{engagement_id}", "patch"),
        ("/api/v1/engagements/{engagement_id}", "delete"),
        ("/api/v1/engagements/{engagement_id}/runs", "post"),
        ("/api/v1/engagements/{engagement_id}/runs", "get"),
        ("/api/v1/engagements/{engagement_id}/runs/{run_id}", "get"),
        ("/api/v1/engagements/{engagement_id}/runs/{run_id}", "delete"),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}",
            "delete",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/approve",
            "post",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/discard",
            "post",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs",
            "post",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/execute",
            "post",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/contacts",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/generate",
            "post",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}",
            "get",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}",
            "patch",
        ),
        (
            "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}",
            "delete",
        ),
    }
    actual_operations = {
        (path, method)
        for path, operations in paths.items()
        if path.startswith("/api/v1/engagements")
        for method in operations
        if method in {"get", "post", "put", "patch", "delete"}
    }

    assert len(expected_operations) == 24
    assert actual_operations == expected_operations


@pytest.mark.asyncio
async def test_contact_discovery_target_roles_error_maps_to_structured_422() -> None:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/future-contact-discovery-route",
        "raw_path": b"/future-contact-discovery-route",
        "query_string": b"",
        "headers": [],
        "server": ("test", 80),
        "client": ("test", 1234),
    }
    error = ContactDiscoveryTargetRolesRequiredError()
    response = await contact_discovery_target_roles_required_handler(
        Request(scope), error
    )

    assert app.exception_handlers[ContactDiscoveryTargetRolesRequiredError] is (
        contact_discovery_target_roles_required_handler
    )
    assert response.status_code == 422
    assert json.loads(response.body) == {
        "detail": {"code": error.code, "message": error.message}
    }
