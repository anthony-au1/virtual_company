from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from virtual_company.api.dependencies import (
    get_engagement_contact_service,
    get_engagement_outreach_generation_service,
)
from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementValidationError,
    OutreachChannel,
    OutreachMessageType,
)
from virtual_company.domain.engagement.dtos import (
    OutreachDraftFailure,
    OutreachDraftProjection,
    OutreachGenerationBatchResult,
    OutreachGenerationContactResult,
)
from virtual_company.main import app


class EngagementStub:
    def __init__(self) -> None:
        self.engagement_id, self.run_id, self.strategy_id = uuid4(), uuid4(), uuid4()

    async def get_strategy(self, engagement_id: UUID, run_id: UUID, strategy_id: UUID):
        if (engagement_id, run_id, strategy_id) == (
            self.engagement_id,
            self.run_id,
            self.strategy_id,
        ):
            return object()
        return None


class ContactStub:
    def __init__(self, strategy_id: UUID) -> None:
        self.discovery_run = SimpleNamespace(
            id=uuid4(), engagement_strategy_id=strategy_id
        )
        self.drafts: dict[UUID, SimpleNamespace] = {}
        self.parent_ids: tuple[UUID, UUID, UUID] | None = None

    def nested(self, engagement_id, engagement_run_id, strategy_id, run_id):
        return (
            self.parent_ids == (engagement_id, engagement_run_id, strategy_id)
            and self.discovery_run.id == run_id
            and self.discovery_run.engagement_strategy_id == strategy_id
        )

    async def get_nested_discovery_run(
        self, engagement_id, engagement_run_id, strategy_id, run_id
    ):
        if not self.nested(engagement_id, engagement_run_id, strategy_id, run_id):
            raise EngagementNotFoundError("Contact Discovery Run not found")
        return self.discovery_run

    async def list_nested_drafts(
        self, engagement_id, engagement_run_id, strategy_id, run_id, *, limit, offset
    ):
        await self.get_nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, run_id
        )
        return await self.list_drafts_for_run(run_id, limit=limit, offset=offset)

    async def get_nested_draft(
        self, engagement_id, engagement_run_id, strategy_id, run_id, draft_id
    ):
        await self.get_nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, run_id
        )
        draft = await self.get_draft_for_run(run_id, draft_id)
        if draft is None:
            raise EngagementNotFoundError("Outreach Draft not found")
        return draft

    async def update_nested_draft(
        self, engagement_id, engagement_run_id, strategy_id, run_id, draft_id, data
    ):
        await self.get_nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, run_id
        )
        result = await self.update_draft_for_run(run_id, draft_id, data)
        if result is None:
            raise EngagementNotFoundError("Outreach Draft not found")
        return result

    async def delete_nested_draft(
        self, engagement_id, engagement_run_id, strategy_id, run_id, draft_id
    ):
        await self.get_nested_discovery_run(
            engagement_id, engagement_run_id, strategy_id, run_id
        )
        if not await self.delete_draft_for_run(run_id, draft_id):
            raise EngagementNotFoundError("Outreach Draft not found")
        return True

    async def get_discovery_run_for_strategy(self, run_id: UUID, strategy_id: UUID):
        if (
            run_id == self.discovery_run.id
            and strategy_id == self.discovery_run.engagement_strategy_id
        ):
            return self.discovery_run
        return None

    async def get_discovery_run(self, run_id: UUID):
        return self.discovery_run if run_id == self.discovery_run.id else None

    async def get_drafts_for_run_ids(self, run_id: UUID, draft_ids: list[UUID]):
        return [self.drafts[item] for item in draft_ids if item in self.drafts]

    async def list_drafts_for_run(self, run_id: UUID, *, limit: int, offset: int):
        ordered = sorted(
            self.drafts.values(),
            key=lambda item: (item.created_at, str(item.id)),
            reverse=True,
        )
        return ordered[offset : offset + limit], len(ordered)

    async def get_draft_for_run(self, run_id: UUID, draft_id: UUID):
        draft = self.drafts.get(draft_id)
        return draft if draft and draft.discovery_run_id == run_id else None

    async def update_draft_for_run(self, run_id: UUID, draft_id: UUID, data):
        draft = await self.get_draft_for_run(run_id, draft_id)
        if draft is None:
            return None
        subject = data.subject if "subject" in data.model_fields_set else draft.subject
        if draft.channel == OutreachChannel.EMAIL.value and not subject:
            raise EngagementValidationError("EMAIL drafts require a subject")
        if draft.channel == OutreachChannel.LINKEDIN.value and subject is not None:
            raise EngagementValidationError("LINKEDIN drafts must not have a subject")
        for name in data.model_fields_set:
            setattr(draft, name, getattr(data, name))
        draft.updated_at = datetime.now(UTC)
        return draft

    async def delete_draft_for_run(self, run_id: UUID, draft_id: UUID):
        if await self.get_draft_for_run(run_id, draft_id) is None:
            return False
        del self.drafts[draft_id]
        return True

    def add_draft(
        self,
        *,
        contact_id: UUID | None = None,
        channel: str = "EMAIL",
        body: str = "Draft body",
        subject: str | None = "Subject",
        created_at: datetime | None = None,
    ) -> SimpleNamespace:
        now = created_at or datetime.now(UTC)
        draft = SimpleNamespace(
            id=uuid4(),
            engagement_contact_id=contact_id or uuid4(),
            discovery_run_id=self.discovery_run.id,
            message_type=OutreachMessageType.INITIAL.value,
            channel=channel,
            subject=subject,
            body=body,
            created_at=now,
            updated_at=now,
        )
        self.drafts[draft.id] = draft
        return draft


class GeneratorStub:
    def __init__(self, contacts: ContactStub) -> None:
        self.contacts = contacts
        self.requests = []
        self.error: Exception | None = None

    async def generate(self, request, **_ownership):
        self.requests.append(request)
        if self.error:
            raise self.error
        saved = self.contacts.add_draft(contact_id=request.contact_ids[0])
        failed_contact_id = request.contact_ids[1]
        return OutreachGenerationBatchResult(
            contact_discovery_run_id=request.contact_discovery_run_id,
            requested_count=2,
            successful_count=1,
            failed_count=1,
            results=[
                OutreachGenerationContactResult(
                    contact_id=request.contact_ids[0], draft_id=saved.id
                ),
                OutreachGenerationContactResult(
                    contact_id=failed_contact_id,
                    error_category="provider_error",
                    error_message="Draft generation could not be completed.",
                ),
            ],
            drafts=[
                OutreachDraftProjection(
                    id=saved.id,
                    contact_id=saved.engagement_contact_id,
                    contact_discovery_run_id=self.contacts.discovery_run.id,
                    message_type=OutreachMessageType.INITIAL,
                    channel=OutreachChannel.EMAIL,
                    subject=saved.subject,
                    body=saved.body,
                    created_at=saved.created_at,
                    updated_at=saved.updated_at,
                )
            ],
            failures=[
                OutreachDraftFailure(
                    contact_id=failed_contact_id,
                    error_category="provider_error",
                    error="Draft generation could not be completed.",
                )
            ],
        )


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def mount_services(engagement: EngagementStub, contacts: ContactStub, generator):
    contacts.parent_ids = (
        engagement.engagement_id,
        engagement.run_id,
        engagement.strategy_id,
    )
    app.dependency_overrides[get_engagement_outreach_generation_service] = lambda: (
        generator
    )
    app.dependency_overrides[get_engagement_contact_service] = lambda: contacts


def collection_path(engagement: EngagementStub, contacts: ContactStub) -> str:
    return (
        f"/api/v1/engagements/{engagement.engagement_id}/runs/{engagement.run_id}"
        f"/strategies/{engagement.strategy_id}/contact-discovery-runs/"
        f"{contacts.discovery_run.id}/outreach-drafts"
    )


def test_generate_returns_persisted_drafts_and_safe_partial_failures():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    generator = GeneratorStub(contacts)
    mount_services(engagement, contacts, generator)

    response = TestClient(app).post(
        f"{collection_path(engagement, contacts)}/generate",
        json={
            "contact_ids": [str(uuid4()), str(uuid4())],
            "message_type": "INITIAL",
            "channel": "EMAIL",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["requested_count"] == 2
    assert payload["successful_count"] == payload["failed_count"] == 1
    assert payload["drafts"][0]["body"] == "Draft body"
    assert "reason" not in payload["drafts"][0]
    assert payload["failures"][0]["error_category"] == "provider_error"
    assert len(generator.requests) == 1


def test_generation_rejects_invalid_contact_selections_before_service_call():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    generator = GeneratorStub(contacts)
    mount_services(engagement, contacts, generator)
    client = TestClient(app)
    path = f"{collection_path(engagement, contacts)}/generate"

    empty = client.post(
        path,
        json={"contact_ids": [], "message_type": "INITIAL", "channel": "EMAIL"},
    )
    duplicate_id = str(uuid4())
    duplicate = client.post(
        path,
        json={
            "contact_ids": [duplicate_id, duplicate_id],
            "message_type": "INITIAL",
            "channel": "EMAIL",
        },
    )
    invalid_enum = client.post(
        path,
        json={
            "contact_ids": [str(uuid4())],
            "message_type": "NOPE",
            "channel": "EMAIL",
        },
    )
    too_many = client.post(
        path,
        json={
            "contact_ids": [str(uuid4()) for _ in range(11)],
            "message_type": "INITIAL",
            "channel": "EMAIL",
        },
    )

    assert [
        empty.status_code,
        duplicate.status_code,
        invalid_enum.status_code,
        too_many.status_code,
    ] == [422] * 4
    assert generator.requests == []


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (EngagementNotFoundError("Contact Discovery Run not found"), 404),
        (EngagementConflictError("Run is not completed"), 409),
        (EngagementValidationError("Contact selection exceeds limit"), 422),
    ],
)
def test_generation_maps_batch_errors_without_exposing_provider_details(
    error: Exception, expected_status: int
):
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    generator = GeneratorStub(contacts)
    generator.error = error
    mount_services(engagement, contacts, generator)

    response = TestClient(app).post(
        f"{collection_path(engagement, contacts)}/generate",
        json={
            "contact_ids": [str(uuid4())],
            "message_type": "INITIAL",
            "channel": "EMAIL",
        },
    )

    assert response.status_code == expected_status
    assert "traceback" not in response.text.lower()


def test_run_scoped_list_detail_update_and_delete():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    first = contacts.add_draft(created_at=datetime(2026, 1, 1, tzinfo=UTC))
    latest = contacts.add_draft(created_at=datetime(2026, 1, 2, tzinfo=UTC))
    mount_services(engagement, contacts, GeneratorStub(contacts))
    client = TestClient(app)
    path = collection_path(engagement, contacts)

    listed = client.get(path, params={"limit": 1, "offset": 0})
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert listed.json()["items"][0]["id"] == str(latest.id)

    detail = client.get(f"{path}/{first.id}")
    assert detail.status_code == 200
    assert detail.json()["contact_id"] == str(first.engagement_contact_id)

    updated = client.patch(
        f"{path}/{first.id}", json={"subject": "Edited subject"}
    )
    assert updated.status_code == 200
    assert updated.json()["subject"] == "Edited subject"
    assert updated.json()["body"] == "Draft body"

    removed_field = client.patch(f"{path}/{first.id}", json={"reason": None})
    assert removed_field.status_code == 422

    assert client.delete(f"{path}/{first.id}").status_code == 204
    assert client.get(f"{path}/{first.id}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"body": None},
        {"body": " "},
        {"body": "x" * 4001},
        {"subject": "x" * 201},
        {"unknown": "value"},
    ],
)
def test_patch_rejects_empty_or_invalid_edits(body):
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    draft = contacts.add_draft()
    mount_services(engagement, contacts, GeneratorStub(contacts))

    response = TestClient(app).patch(
        f"{collection_path(engagement, contacts)}/{draft.id}", json=body
    )

    assert response.status_code == 422


def test_patch_enforces_subject_by_channel_and_wrong_run_is_hidden():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    email_draft = contacts.add_draft()
    linkedin_draft = contacts.add_draft(channel="LINKEDIN", subject=None)
    mount_services(engagement, contacts, GeneratorStub(contacts))
    client = TestClient(app)
    path = collection_path(engagement, contacts)

    assert (
        client.patch(f"{path}/{email_draft.id}", json={"subject": None}).status_code
        == 422
    )
    assert (
        client.patch(f"{path}/{linkedin_draft.id}", json={"subject": "Hi"}).status_code
        == 422
    )
    assert client.get(f"{path}/{uuid4()}").status_code == 404

    other_run_id = uuid4()
    wrong_run_path = path.rsplit("/", 1)[0] + f"/{other_run_id}/outreach-drafts"
    assert client.get(f"{wrong_run_path}/{email_draft.id}").status_code == 404


def test_draft_history_maps_missing_nested_resource_to_404():
    engagement = EngagementStub()
    contacts = ContactStub(engagement.strategy_id)
    mount_services(engagement, contacts, GeneratorStub(contacts))
    missing_run_path = collection_path(engagement, contacts).replace(
        str(contacts.discovery_run.id), str(uuid4())
    )

    assert TestClient(app).get(missing_run_path).status_code == 404


def test_outreach_draft_routes_are_exposed_in_openapi():
    paths = app.openapi()["paths"]
    suffix = "/contact-discovery-runs/{discovery_run_id}/outreach-drafts"
    collection = (
        "/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/"
        "{strategy_id}" + suffix
    )
    detail = f"{collection}/{{draft_id}}"
    assert set(paths[collection]) == {"get"}
    assert "404" in paths[collection]["get"]["responses"]
    assert f"{collection}/generate" in paths
    assert set(paths[detail]) == {"get", "patch", "delete"}
    assert "limit" in str(paths[collection]["get"]["parameters"])
