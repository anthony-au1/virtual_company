"""Unit tests for isolated Outreach Draft generation."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from virtual_company.config import Settings
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryRunStatus,
    EngagementConflictError,
    OutreachChannel,
    OutreachMessageType,
)
from virtual_company.domain.engagement.dtos import OutreachGenerationRequest
from virtual_company.llm import InstrumentedLLMProvider, LLMRole
from virtual_company.services import engagement_outreach_generation as generation


class SessionStub:
    def __init__(self) -> None:
        self.active = False

    @asynccontextmanager
    async def begin(self):
        self.active = True
        try:
            yield
        finally:
            self.active = False


def _context() -> tuple[object, list[object]]:
    exploration = SimpleNamespace(name="Research", business_context="Market context")
    company = SimpleNamespace(
        name="Acme",
        website="https://acme.example",
        domain="acme.example",
        industry="Software",
        country="AU",
        state=None,
        city="Melbourne",
        employee_number=50,
    )
    target = SimpleNamespace(
        exploration_company=SimpleNamespace(company=company),
        engagement_run=SimpleNamespace(
            engagement=SimpleNamespace(
                name="Campaign",
                description="Campaign context",
                exploration=exploration,
            )
        ),
    )
    strategy = SimpleNamespace(
        status="APPROVED",
        name="Integration strategy",
        value_proposition="Improve integration workflows",
        outreach_angle="Discuss integration",
        target_roles=[{"role": "CTO", "priority": 1, "reason": "Owns technology"}],
        reasoning="Supported by the selected evidence.",
        engagement_target=target,
        hypothesis_associations=[],
    )
    contacts = [
        SimpleNamespace(
            id=uuid4(),
            full_name=name,
            job_title="CTO",
            company_name="Acme",
            email=None,
            linkedin_url=None,
            verification_status="PARTIALLY_VERIFIED",
            discovery_reason="Matches the approved target role.",
            source_urls=[
                {
                    "url": "https://acme.example/team",
                    "description": "Leadership listing",
                }
            ],
        )
        for name in ("Alex Smith", "Jamie Lee")
    ]
    return strategy, contacts


def _install_repositories(monkeypatch, strategy, contacts, status="COMPLETED"):
    class Contacts:
        def __init__(self, _session):
            pass

        async def get_discovery_run(self, _run_id):
            return SimpleNamespace(
                status=status,
                engagement_strategy_id=uuid4(),
            )

        async def get_discovery_run_for_update(self, _run_id):
            return SimpleNamespace(id=_run_id, engagement_strategy_id=uuid4())

        async def get_contact_for_run_for_update(self, contact_id, _run_id):
            return next((item for item in contacts if item.id == contact_id), None)

        async def create_draft(self, contact_id, data):
            now = datetime.now(UTC)
            return SimpleNamespace(
                id=uuid4(),
                engagement_contact_id=contact_id,
                subject=data.subject,
                body=data.body,
                reason=data.reason,
                created_at=now,
                updated_at=now,
            )

        async def get_contacts_for_run_ids(self, _run_id, requested):
            return [contact for contact in contacts if contact.id in requested]

    class Strategies:
        def __init__(self, _session):
            pass

        async def get_discovery_context(self, _strategy_id):
            return strategy

    monkeypatch.setattr(generation, "EngagementContactRepository", Contacts)
    monkeypatch.setattr(generation, "EngagementStrategyRepository", Strategies)


class FakeProvider:
    def __init__(self, session: SessionStub, *, fail_contact=None, channel="EMAIL"):
        self.session = session
        self.fail_contact = fail_contact
        self.channel = channel
        self.prompts: list[str] = []
        self.calls = 0

    async def generate_structured(
        self, *, system_prompt, user_prompt, response_model, **_kwargs
    ):
        assert system_prompt
        assert not self.session.active
        self.calls += 1
        self.prompts.append(user_prompt)
        if self.fail_contact and self.fail_contact in user_prompt:
            raise RuntimeError("private provider detail")
        return {
            "subject": "A relevant introduction" if self.channel == "EMAIL" else None,
            "body": "Would you be open to a brief conversation?",
            "reason": "The strategy's integration angle relates to the CTO role.",
        }


@pytest.mark.asyncio
async def test_generates_each_contact_independently_and_persists_reason(monkeypatch):
    strategy, contacts = _context()
    _install_repositories(monkeypatch, strategy, contacts)
    session = SessionStub()
    provider = FakeProvider(session)
    service = generation.EngagementOutreachGenerationService(
        session, provider, settings=Settings()
    )

    result = await service.generate(
        OutreachGenerationRequest(
            contact_discovery_run_id=uuid4(),
            contact_ids=[item.id for item in contacts],
            message_type=OutreachMessageType.INITIAL,
            channel=OutreachChannel.EMAIL,
        )
    )

    assert provider.calls == 2
    assert (result.requested_count, result.successful_count, result.failed_count) == (
        2,
        2,
        0,
    )
    assert all(item.draft_id is not None for item in result.results)
    assert len(result.drafts) == 2
    assert result.successful_count == len(result.drafts)
    assert all('"approved_strategy"' in prompt for prompt in provider.prompts)
    assert all('"source_attributions"' in prompt for prompt in provider.prompts)


@pytest.mark.asyncio
async def test_generation_partial_success_uses_safe_provider_error(monkeypatch):
    strategy, contacts = _context()
    _install_repositories(monkeypatch, strategy, contacts)
    session = SessionStub()
    provider = FakeProvider(session, fail_contact=contacts[0].full_name)
    service = generation.EngagementOutreachGenerationService(session, provider)
    result = await service.generate(
        OutreachGenerationRequest(
            contact_discovery_run_id=uuid4(),
            contact_ids=[item.id for item in contacts],
            message_type="FOLLOW_UP",
            channel="EMAIL",
        )
    )

    assert (result.successful_count, result.failed_count) == (1, 1)
    failed = next(item for item in result.results if item.draft_id is None)
    assert failed.error_category == "provider_error"
    assert failed.error_message == "Draft generation could not be completed."
    assert "private provider detail" not in failed.error_message
    assert len(result.drafts) == len(result.failures) == 1


@pytest.mark.asyncio
async def test_projection_failure_is_reported_before_draft_transaction_commits(monkeypatch):
    strategy, contacts = _context()
    _install_repositories(monkeypatch, strategy, contacts)
    session = SessionStub()
    service = generation.EngagementOutreachGenerationService(
        session, FakeProvider(session)
    )

    def fail_projection(_draft, _request):
        assert session.active
        raise RuntimeError("projection failed")

    monkeypatch.setattr(generation, "_draft_projection", fail_projection)
    result = await service.generate(
        OutreachGenerationRequest(
            contact_discovery_run_id=uuid4(),
            contact_ids=[contacts[0].id],
            message_type="INITIAL",
            channel="EMAIL",
        )
    )

    assert not session.active
    assert (result.successful_count, result.failed_count) == (0, 1)
    assert result.drafts == []
    assert len(result.failures) == 1
    assert result.failures[0].error_category == "persistence_error"


@pytest.mark.asyncio
async def test_ineligible_run_is_rejected_before_any_provider_call(monkeypatch):
    strategy, contacts = _context()
    _install_repositories(
        monkeypatch, strategy, contacts, status=ContactDiscoveryRunStatus.RUNNING.value
    )
    provider = FakeProvider(SessionStub())
    service = generation.EngagementOutreachGenerationService(SessionStub(), provider)

    with pytest.raises(EngagementConflictError, match="completed"):
        await service.generate(
            OutreachGenerationRequest(
                contact_discovery_run_id=uuid4(),
                contact_ids=[contacts[0].id],
                message_type="INITIAL",
                channel="EMAIL",
            )
        )
    assert provider.calls == 0


@pytest.mark.asyncio
async def test_channel_subject_contracts_are_validated_per_contact(monkeypatch):
    strategy, contacts = _context()
    _install_repositories(monkeypatch, strategy, contacts)
    session = SessionStub()
    provider = FakeProvider(session, channel="LINKEDIN")
    service = generation.EngagementOutreachGenerationService(session, provider)
    result = await service.generate(
        OutreachGenerationRequest(
            contact_discovery_run_id=uuid4(),
            contact_ids=[contacts[0].id],
            message_type="INITIAL",
            channel="LINKEDIN",
        )
    )
    assert result.successful_count == 1

    provider.channel = "LINKEDIN"
    email_service = generation.EngagementOutreachGenerationService(session, provider)
    invalid_email_result = await email_service.generate(
        OutreachGenerationRequest(
            contact_discovery_run_id=uuid4(),
            contact_ids=[contacts[0].id],
            message_type="INITIAL",
            channel="EMAIL",
        )
    )
    assert invalid_email_result.successful_count == 0
    assert invalid_email_result.results[0].error_category == "invalid_output"


def test_generation_request_rejects_empty_and_duplicate_selection():
    run_id = uuid4()
    with pytest.raises(ValidationError, match="contact_ids"):
        OutreachGenerationRequest(
            contact_discovery_run_id=run_id,
            contact_ids=[],
            message_type="INITIAL",
            channel="EMAIL",
        )
    contact_id = uuid4()
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        OutreachGenerationRequest(
            contact_discovery_run_id=run_id,
            contact_ids=[contact_id, contact_id],
            message_type="INITIAL",
            channel="EMAIL",
        )


@pytest.mark.asyncio
async def test_configured_batch_limit_rejects_before_database_or_provider(monkeypatch):
    strategy, contacts = _context()
    _install_repositories(monkeypatch, strategy, contacts)
    session = SessionStub()
    provider = FakeProvider(session)
    service = generation.EngagementOutreachGenerationService(
        session,
        provider,
        settings=Settings(engagement_outreach_generation_max_contacts=1),
    )
    with pytest.raises(ValueError, match="batch limit"):
        await service.generate(
            OutreachGenerationRequest(
                contact_discovery_run_id=uuid4(),
                contact_ids=[contact.id for contact in contacts],
                message_type="INITIAL",
                channel="EMAIL",
            )
        )
    assert provider.calls == 0
    assert not session.active


@pytest.mark.asyncio
async def test_provider_concurrency_is_bounded_and_timeout_covers_each_provider_attempt(
    monkeypatch,
):
    strategy, contacts = _context()
    _install_repositories(monkeypatch, strategy, contacts)

    class DelayedProvider:
        def __init__(self, delay: float):
            self.delay = delay
            self.active = 0
            self.max_active = 0
            self.calls = 0

        async def generate_structured(
            self, *, system_prompt, user_prompt, response_model, **_kwargs
        ):
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            try:
                await asyncio.sleep(self.delay)
            finally:
                self.active -= 1
            return {
                "subject": "A relevant introduction",
                "body": "Would you be open to a conversation?",
                "reason": "Relevant to the approved Strategy.",
            }

    bounded_provider = DelayedProvider(delay=0.005)
    bounded_service = generation.EngagementOutreachGenerationService(
        SessionStub(),
        bounded_provider,
        settings=Settings(
            engagement_outreach_generation_concurrency=1,
            engagement_outreach_generation_timeout_seconds=0.05,
        ),
    )
    request = OutreachGenerationRequest(
        contact_discovery_run_id=uuid4(),
        contact_ids=[contact.id for contact in contacts],
        message_type="INITIAL",
        channel="EMAIL",
    )
    bounded_result = await bounded_service.generate(request)
    assert bounded_result.successful_count == 2
    assert bounded_provider.max_active == 1

    timeout_provider = DelayedProvider(delay=1)
    timeout_service = generation.EngagementOutreachGenerationService(
        SessionStub(),
        timeout_provider,
        settings=Settings(engagement_outreach_generation_timeout_seconds=0.001),
    )
    timeout_result = await timeout_service.generate(
        request.model_copy(update={"contact_ids": [contacts[0].id]})
    )
    assert timeout_result.successful_count == 0
    assert timeout_result.failed_count == 1
    assert timeout_result.failures[0].error_category == "timeout"


@pytest.mark.asyncio
async def test_factory_uses_dedicated_role_and_disables_io_capture(monkeypatch):
    provider = FakeProvider(SessionStub())

    class RegistryStub:
        def __init__(self, _settings):
            pass

        def for_role(self, role):
            assert role is LLMRole.ENGAGEMENT_OUTREACH_GENERATION
            return provider

    monkeypatch.setattr(generation, "LLMRegistry", RegistryStub)
    service = generation.create_configured_engagement_outreach_generation_service(
        SessionStub(), Settings()
    )
    assert isinstance(service._provider, InstrumentedLLMProvider)
    assert service._provider._capture_io_override is False


def test_context_keeps_hypotheses_facts_and_evidence_distinct():
    strategy, contacts = _context()
    evidence = SimpleNamespace(
        id=uuid4(),
        claim="The company is expanding its platform integrations.",
        supporting_excerpt="The product supports additional integrations.",
        source_title="Product page",
        source_url="https://acme.example/product",
    )
    fact = SimpleNamespace(
        id=uuid4(), statement="The product supports integrations.", evidence=[evidence]
    )
    hypothesis = SimpleNamespace(
        id=uuid4(),
        statement="Integration complexity may be a concern.",
        facts=[fact],
    )
    strategy.hypothesis_associations = [
        SimpleNamespace(exploration_hypothesis=hypothesis)
    ]

    context = generation._bounded_prompt_context(
        strategy,
        contacts[0],
        OutreachMessageType.INITIAL,
        OutreachChannel.EMAIL,
    )

    selected = context["selected_hypotheses"]
    assert selected[0]["statement"] == "Integration complexity may be a concern."
    assert selected[0]["supporting_facts"][0]["statement"] == (
        "The product supports integrations."
    )
    assert selected[0]["supporting_facts"][0]["evidence"][0]["excerpt"] == (
        "The product supports additional integrations."
    )


def _strategy_with_fact_context(
    hypothesis_specs: list[tuple[int, list[tuple[int, str]]]],
):
    strategy, contacts = _context()
    associations = []
    for hypothesis_id, facts in hypothesis_specs:
        hypothesis = SimpleNamespace(
            id=UUID(int=hypothesis_id),
            statement=f"Hypothesis {hypothesis_id}",
            facts=[
                SimpleNamespace(
                    id=UUID(int=fact_id),
                    statement=f"Fact {fact_id}",
                    evidence=[
                        SimpleNamespace(
                            id=uuid4(),
                            claim=f"Claim {fact_id}",
                            supporting_excerpt=excerpt,
                            source_title="Evidence page",
                            source_url="https://acme.example/evidence",
                        )
                    ],
                )
                for fact_id, excerpt in facts
            ],
        )
        associations.append(SimpleNamespace(exploration_hypothesis=hypothesis))
    strategy.hypothesis_associations = associations
    return strategy, contacts[0]


def _serialized_size(context: dict[str, object]) -> int:
    return len(json.dumps(context, ensure_ascii=False))


def _build_context(strategy, contact):
    return generation._bounded_prompt_context(
        strategy,
        contact,
        OutreachMessageType.INITIAL,
        OutreachChannel.EMAIL,
    )


def test_bounded_context_under_limit_preserves_all_context(monkeypatch):
    strategy, contact = _strategy_with_fact_context(
        [(1, [(11, "Small supporting excerpt")])]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 24_000)

    context = _build_context(strategy, contact)

    assert context["selected_hypotheses"][0]["supporting_facts"][0]["statement"] == (
        "Fact 11"
    )
    assert context["contact"]["full_name"] == contact.full_name
    assert context["approved_strategy"]["name"] == strategy.name
    assert context["request"] == {"message_type": "INITIAL", "channel": "EMAIL"}
    assert _serialized_size(context) <= 24_000


def test_bounded_context_removes_only_required_fact_and_keeps_hypothesis(
    monkeypatch,
):
    strategy, contact = _strategy_with_fact_context(
        [(1, [(11, "a" * 1_800), (12, "b" * 1_800)])]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 1_000_000)
    expected = _build_context(strategy, contact)
    expected["selected_hypotheses"][0]["supporting_facts"].pop()
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", _serialized_size(expected))

    context = _build_context(strategy, contact)

    assert context == expected
    assert len(context["selected_hypotheses"]) == 1
    assert [
        fact["statement"]
        for fact in context["selected_hypotheses"][0]["supporting_facts"]
    ] == ["Fact 11"]


def test_facts_are_removed_from_lower_priority_hypothesis_first(monkeypatch):
    strategy, contact = _strategy_with_fact_context(
        [(1, [(11, "a" * 1_800)]), (2, [(22, "b" * 1_800)])]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 1_000_000)
    expected = _build_context(strategy, contact)
    expected["selected_hypotheses"][1]["supporting_facts"].pop()
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", _serialized_size(expected))

    context = _build_context(strategy, contact)

    assert context == expected
    assert [item["statement"] for item in context["selected_hypotheses"]] == [
        "Hypothesis 1",
        "Hypothesis 2",
    ]
    assert context["selected_hypotheses"][0]["supporting_facts"][0]["statement"] == (
        "Fact 11"
    )
    assert context["selected_hypotheses"][1]["supporting_facts"] == []


def test_hypotheses_are_removed_only_after_all_supporting_facts(monkeypatch):
    strategy, contact = _strategy_with_fact_context(
        [(1, [(11, "a" * 1_800)]), (2, [(22, "b" * 1_800)])]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 1_000_000)
    no_facts = _build_context(strategy, contact)
    for hypothesis in no_facts["selected_hypotheses"]:
        hypothesis["supporting_facts"].clear()
    expected = json.loads(json.dumps(no_facts, ensure_ascii=False))
    expected["selected_hypotheses"].pop()
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", _serialized_size(expected))

    context = _build_context(strategy, contact)

    assert context == expected
    assert [item["statement"] for item in context["selected_hypotheses"]] == [
        "Hypothesis 1"
    ]


def test_oversized_mandatory_context_raises_without_hypotheses(monkeypatch):
    strategy, contacts = _context()
    contact = contacts[0]
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 100)

    with pytest.raises(
        ValueError, match="Outreach context exceeds the configured size bound"
    ):
        _build_context(strategy, contact)


def test_actual_limit_output_is_valid_json_and_keeps_mandatory_fields(monkeypatch):
    strategy, contact = _strategy_with_fact_context(
        [
            (
                hypothesis_id,
                [(hypothesis_id * 10 + index, "é" * 1_800) for index in range(1, 6)],
            )
            for hypothesis_id in range(1, 9)
        ]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 24_000)
    monkeypatch.setattr(generation, "_MAX_STRING_CHARS", 2_000)

    context = _build_context(strategy, contact)
    serialized = json.dumps(context, ensure_ascii=False)
    decoded = json.loads(serialized)

    assert decoded == context
    assert len(serialized) <= 24_000
    assert context["contact"]["full_name"] == contact.full_name
    assert context["approved_strategy"]["name"] == strategy.name
    assert context["request"] == {"message_type": "INITIAL", "channel": "EMAIL"}


def test_nested_evidence_disappears_with_its_supporting_fact(monkeypatch):
    strategy, contact = _strategy_with_fact_context(
        [(1, [(11, "evidence marker " + "x" * 1_800)])]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 1_000_000)
    expected = _build_context(strategy, contact)
    expected["selected_hypotheses"][0]["supporting_facts"].pop()
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", _serialized_size(expected))

    context = _build_context(strategy, contact)

    assert context == expected
    assert context["selected_hypotheses"][0]["supporting_facts"] == []
    assert "evidence marker" not in json.dumps(context, ensure_ascii=False)


def test_context_trimming_is_deterministic_and_does_not_mutate_entities(monkeypatch):
    strategy, contact = _strategy_with_fact_context(
        [(1, [(11, "a" * 1_800)]), (2, [(22, "b" * 1_800)])]
    )
    monkeypatch.setattr(generation, "_MAX_CONTEXT_CHARS", 1_000_000)
    original = _build_context(strategy, contact)
    monkeypatch.setattr(
        generation, "_MAX_CONTEXT_CHARS", _serialized_size(original) - 100
    )
    first = _build_context(strategy, contact)
    second = _build_context(strategy, contact)

    assert first == second
    assert len(strategy.hypothesis_associations) == 2
    assert [
        len(association.exploration_hypothesis.facts)
        for association in strategy.hypothesis_associations
    ] == [1, 1]
    assert first["contact"] == original["contact"]
    assert first["approved_strategy"] == original["approved_strategy"]
    assert first["request"] == original["request"]
