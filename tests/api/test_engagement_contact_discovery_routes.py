from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from virtual_company.api.dependencies import (
    get_engagement_contact_service,
    get_engagement_service,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
)
from virtual_company.domain.engagement.dtos import ContactDiscoveryRunCreate
from virtual_company.main import app
from virtual_company.task_queue.tasks import execute_workflow


class EngagementStub:
    def __init__(self):
        self.engagement_id, self.run_id, self.strategy_id = uuid4(), uuid4(), uuid4()
        self.strategy_exists = True

    async def get_strategy(self, engagement_id, run_id, strategy_id):
        if self.strategy_exists and (engagement_id, run_id, strategy_id) == (
            self.engagement_id,
            self.run_id,
            self.strategy_id,
        ):
            return object()
        return None


class ContactStub:
    def __init__(self, strategy_id: UUID):
        self.strategy_id = strategy_id
        self.runs = []
        self.contacts = []
        self.create_error = None
        self.schedule_error = None
        self.scheduled = []
        self.create_calls = []
        self.execution_id = uuid4()

    @staticmethod
    def run(strategy_id, *, status="QUEUED", error_message=None, created_at=None):
        now = created_at or datetime.now(UTC)
        return SimpleNamespace(
            id=uuid4(),
            engagement_strategy_id=strategy_id,
            status=status,
            error_message=error_message,
            created_at=now,
            started_at=None,
            completed_at=None,
            updated_at=now,
        )

    async def create_discovery_run(self, data: ContactDiscoveryRunCreate):
        self.create_calls.append(data)
        if self.create_error:
            raise self.create_error
        run = self.run(self.strategy_id)
        self.runs.append(run)
        return run

    async def list_discovery_runs(self, strategy_id):
        if strategy_id != self.strategy_id:
            raise EngagementNotFoundError("Engagement strategy not found")
        return sorted(self.runs, key=lambda item: (item.created_at, str(item.id)))

    async def get_discovery_run_for_strategy(self, run_id, strategy_id):
        return next(
            (
                item
                for item in self.runs
                if item.id == run_id and item.engagement_strategy_id == strategy_id
            ),
            None,
        )

    async def schedule_discovery_run(self, run_id, strategy_id):
        if self.schedule_error:
            raise self.schedule_error
        self.scheduled.append((run_id, strategy_id))
        return self.execution_id

    async def list_contacts_for_strategy(self, run_id, strategy_id):
        if await self.get_discovery_run_for_strategy(run_id, strategy_id) is None:
            return None
        return [item for item in self.contacts if item.discovery_run_id == run_id]


@pytest.fixture(autouse=True)
def clear_dependency_overrides(monkeypatch: pytest.MonkeyPatch):
    app.dependency_overrides.clear()
    monkeypatch.setattr(
        execute_workflow,
        "kiq",
        lambda *_args: pytest.fail("API stub must not dispatch"),
    )
    yield
    app.dependency_overrides.clear()


def mount_services(engagement: EngagementStub, contacts: ContactStub) -> None:
    app.dependency_overrides[get_engagement_service] = lambda: engagement
    app.dependency_overrides[get_engagement_contact_service] = lambda: contacts


def base_path(service: EngagementStub) -> str:
    return (
        f"/api/v1/engagements/{service.engagement_id}/runs/{service.run_id}"
        f"/strategies/{service.strategy_id}/contact-discovery-runs"
    )


def test_create_run_is_separate_from_execution_and_preserves_history():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    mount_services(engagement, contacts)
    client = TestClient(app)

    first = client.post(base_path(engagement))
    second = client.post(base_path(engagement))
    assert first.status_code == second.status_code == 201
    assert first.json()["status"] == "QUEUED"
    assert first.json()["engagement_strategy_id"] == str(engagement.strategy_id)
    assert first.json()["id"] != second.json()["id"]
    assert len(contacts.create_calls) == 2
    assert all(
        item.engagement_strategy_id == engagement.strategy_id
        for item in contacts.create_calls
    )
    assert client.get(base_path(engagement)).json() == [first.json(), second.json()]
    assert contacts.scheduled == []


def test_nested_ownership_missing_resources_and_role_contract():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    mount_services(engagement, contacts)
    client = TestClient(app)

    engagement.strategy_exists = False
    assert client.post(base_path(engagement)).status_code == 404
    engagement.strategy_exists = True
    contacts.create_error = EngagementConflictError(
        "Contact Discovery requires an approved strategy"
    )
    assert client.post(base_path(engagement)).status_code == 409
    contacts.create_error = ContactDiscoveryTargetRolesRequiredError()
    response = client.post(base_path(engagement))
    assert response.status_code == 422
    assert response.json() == {
        "detail": {
            "code": "CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED",
            "message": ContactDiscoveryTargetRolesRequiredError.message,
        }
    }

    run_id = uuid4()
    assert client.get(f"{base_path(engagement)}/{run_id}").status_code == 404
    assert client.get(f"{base_path(engagement)}/{run_id}/contacts").status_code == 404


def test_execute_returns_accepted_status_and_stable_poll_location():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    run = contacts.run(engagement.strategy_id)
    contacts.runs.append(run)
    mount_services(engagement, contacts)
    client = TestClient(app)

    response = client.post(f"{base_path(engagement)}/{run.id}/execute")
    assert response.status_code == 202
    assert response.json()["workflow_execution_id"] == str(contacts.execution_id)
    assert response.json()["id"] == str(run.id)
    assert response.headers["location"] == f"{base_path(engagement)}/{run.id}"
    assert contacts.scheduled == [(run.id, engagement.strategy_id)]


def test_execute_maps_conflict_and_queue_failure_without_leaking_details():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    run = contacts.run(engagement.strategy_id)
    contacts.runs.append(run)
    mount_services(engagement, contacts)
    client = TestClient(app)

    contacts.schedule_error = EngagementConflictError(
        "Contact Discovery Run is terminal"
    )
    conflict = client.post(f"{base_path(engagement)}/{run.id}/execute")
    assert conflict.status_code == 409

    from virtual_company.services.engagement_contact import (
        EngagementContactDiscoveryDispatchError,
    )

    contacts.schedule_error = EngagementContactDiscoveryDispatchError(
        outcome_unknown=True
    )
    unavailable = client.post(f"{base_path(engagement)}/{run.id}/execute")
    assert unavailable.status_code == 503
    assert unavailable.json() == {"detail": "Execution publish outcome is unknown"}

    contacts.schedule_error = EngagementContactDiscoveryDispatchError(
        outcome_unknown=False
    )
    rejected = client.post(f"{base_path(engagement)}/{run.id}/execute")
    assert rejected.status_code == 503
    assert rejected.json() == {"detail": "Execution could not be scheduled"}


def test_get_run_and_contacts_expose_only_persisted_public_fields():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    run = contacts.run(
        engagement.strategy_id, status="FAILED", error_message="safe failure"
    )
    contacts.runs.append(run)
    contact = SimpleNamespace(
        id=uuid4(),
        discovery_run_id=run.id,
        full_name="Alex Chen",
        job_title="CTO",
        company_name="Acme",
        email="alex@acme.example",
        linkedin_url="https://www.linkedin.com/in/alex-chen",
        source_urls=[
            {"url": "https://acme.example/team", "description": "Current CTO listing"}
        ],
        discovery_reason="Target role match",
        verification_status="PARTIALLY_VERIFIED",
        created_at=run.created_at,
        updated_at=run.updated_at,
    )
    contacts.contacts.append(contact)
    mount_services(engagement, contacts)
    client = TestClient(app)

    detail = client.get(f"{base_path(engagement)}/{run.id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "FAILED"
    listed = client.get(f"{base_path(engagement)}/{run.id}/contacts")
    assert listed.status_code == 200
    assert listed.json() == [
        {
            "id": str(contact.id),
            "discovery_run_id": str(run.id),
            "full_name": "Alex Chen",
            "job_title": "CTO",
            "company_name": "Acme",
            "email": "alex@acme.example",
            "linkedin_url": "https://www.linkedin.com/in/alex-chen",
            "source_urls": [
                {
                    "url": "https://acme.example/team",
                    "description": "Current CTO listing",
                }
            ],
            "discovery_reason": "Target role match",
            "verification_status": "PARTIALLY_VERIFIED",
            "created_at": run.created_at.isoformat().replace("+00:00", "Z"),
            "updated_at": run.updated_at.isoformat().replace("+00:00", "Z"),
        }
    ]


def test_contact_discovery_routes_are_documented_in_openapi():
    paths = app.openapi()["paths"]
    collection = (
        "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/"
        "{strategy_id}/contact-discovery-runs"
    )
    detail = f"{collection}/{{discovery_run_id}}"
    assert set(paths[collection]) == {"post", "get"}
    assert paths[collection]["post"]["responses"]["201"]
    assert paths[f"{detail}/execute"]["post"]["responses"]["202"]
    assert set(paths[detail]) == {"get"}
    assert set(paths[f"{detail}/contacts"]) == {"get"}
