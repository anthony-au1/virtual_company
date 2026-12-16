"""Workflow availability HTTP response contract."""

from fastapi.testclient import TestClient

from virtual_company.api.dependencies import get_workflow_availability_service
from virtual_company.main import app
from virtual_company.services.workflow_availability import WorkflowAvailability


def test_get_availability_returns_compact_workflow_flags(monkeypatch) -> None:
    class AvailabilityServiceStub:
        async def get_availability(self) -> WorkflowAvailability:
            return WorkflowAvailability(
                research=True, exploration=True, engagement=False
            )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_workflow_availability_service,
        AvailabilityServiceStub,
    )
    try:
        response = TestClient(app).get("/api/v1/workflows/availability")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "research": True,
        "exploration": True,
        "engagement": False,
    }
