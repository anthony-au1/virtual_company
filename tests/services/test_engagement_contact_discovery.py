"""Grounding, ranking, and provider bounds for Contact Discovery."""

import json
from contextlib import asynccontextmanager
from itertools import permutations
from types import SimpleNamespace
from unicodedata import normalize
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.config import Settings
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import TargetRoleInput
from virtual_company.llm import LLMRateLimitError
from virtual_company.services.engagement_contact import (
    EngagementContactDiscoveryDispatchError,
    EngagementContactService,
)
from virtual_company.services.engagement_contact_discovery import (
    EngagementContactDiscoveryService,
    _Context,
    _project_context,
)
from virtual_company.services.engagement_contact_matching import (
    RankedContact,
    ground_contact,
    public_source_url,
    rank_and_deduplicate,
    source_url_key,
)
from virtual_company.tools.web_fetch import WebFetchHttpError, WebPage
from virtual_company.tools.web_search import (
    SearchResponse,
    SearchResult,
    WebSearchTimeoutError,
)
from virtual_company.workflows.engagement.schemas import ContactFinding, ContactFindings


def test_configured_contact_discovery_uses_dedicated_role_without_io_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from virtual_company.llm import InstrumentedLLMProvider, LLMRole
    from virtual_company.services import engagement_contact_discovery as module

    resolved_roles: list[LLMRole] = []
    provider = MagicMock()

    class RegistryStub:
        def __init__(self, settings: Settings) -> None:
            self.settings = settings

        def for_role(self, role: LLMRole) -> object:
            resolved_roles.append(role)
            return provider

    monkeypatch.setattr(module, "LLMRegistry", RegistryStub)
    monkeypatch.setattr(
        module, "create_web_search_tool", lambda settings, *, capture_results: object()
    )
    monkeypatch.setattr(
        module, "create_web_fetch_tool", lambda settings, *, capture_urls: object()
    )

    configured = module.create_configured_engagement_contact_discovery_service(
        MagicMock(), Settings()
    )

    assert resolved_roles == [LLMRole.ENGAGEMENT_CONTACT_DISCOVERY]
    assert isinstance(configured._extraction, InstrumentedLLMProvider)
    assert configured._extraction._provider is provider
    assert configured._extraction._capture_io_override is False


@pytest.mark.parametrize(
    ("publication", "compensation_fails", "outcome_unknown", "compensated"),
    [
        ("definitive", False, False, True),
        ("ambiguous", False, True, False),
        ("definitive", True, False, True),
    ],
)
@pytest.mark.asyncio
async def test_contact_discovery_scheduling_failure_classification_and_compensation(
    monkeypatch: pytest.MonkeyPatch,
    publication: str,
    compensation_fails: bool,
    outcome_unknown: bool,
    compensated: bool,
) -> None:
    from redis.exceptions import ResponseError
    from taskiq import SendTaskError

    from virtual_company.repositories.workflow_execution import (
        WorkflowExecutionRepository,
    )
    from virtual_company.services import (
        engagement_contact_discovery as discovery_module,
    )
    from virtual_company.task_queue.tasks import execute_workflow

    @asynccontextmanager
    async def transaction():
        yield

    session = MagicMock(spec=AsyncSession)
    session.begin = MagicMock(side_effect=transaction)
    service = EngagementContactService(session)
    run_id, strategy_id, execution_id = uuid4(), uuid4(), uuid4()
    service._contacts.get_discovery_run_for_update = AsyncMock(
        return_value=SimpleNamespace(
            id=run_id,
            engagement_strategy_id=strategy_id,
            status="QUEUED",
        )
    )
    service._contacts.has_contacts = AsyncMock(return_value=False)
    service._contacts.has_execution = AsyncMock(return_value=False)
    service._strategies.exists_for_run = AsyncMock(return_value=True)
    service._strategies.get_discovery_context = AsyncMock(
        return_value=SimpleNamespace(status="APPROVED", target_roles=[])
    )
    monkeypatch.setattr(discovery_module, "_project_context", lambda _strategy: None)

    async def create_queued(_repository, _workflow_type, _run_id):
        return SimpleNamespace(id=execution_id)

    compensation_calls: list[UUID] = []

    async def fail_queued(_repository, _workflow_type, failed_run_id):
        compensation_calls.append(failed_run_id)
        if compensation_fails:
            raise RuntimeError("Injected compensation failure")
        return True

    monkeypatch.setattr(WorkflowExecutionRepository, "create_queued", create_queued)
    monkeypatch.setattr(WorkflowExecutionRepository, "fail_queued", fail_queued)

    async def publish(*_args):
        if publication == "definitive":
            error = SendTaskError()
            error.__cause__ = ResponseError("broker rejected message")
            raise error
        raise TimeoutError("broker response was lost")

    monkeypatch.setattr(execute_workflow, "kiq", publish)
    with pytest.raises(EngagementContactDiscoveryDispatchError) as captured:
        await service.schedule_discovery_run(
            run_id,
            strategy_id,
            engagement_id=uuid4(),
            engagement_run_id=uuid4(),
        )
    assert captured.value.outcome_unknown is outcome_unknown
    assert len(compensation_calls) == int(compensated)

ROLES = [
    TargetRoleInput(role="Chief Technology Officer", priority=1, reason="Architecture"),
    TargetRoleInput(role="VP of Engineering", priority=2, reason="Platform"),
]
CONTEXT = _Context("Acme", "acme.example", ROLES, {"campaign": "Integration"})
PROFILE = "https://au.linkedin.com/in/alex-chen?utm_source=directory"


def grounded(
    excerpt: str,
    *,
    name: str = "Alex Chen",
    title: str = "CTO",
    source: str = "https://acme.example/team",
    content: str | None = None,
    page_title: str | None = None,
    content_truncated: bool = False,
    roles: list[TargetRoleInput] | None = None,
    **fields: str | None,
) -> RankedContact | None:
    return ground_contact(
        ContactFinding(full_name=name, job_title=title, excerpt=excerpt, **fields),
        company_name="Acme",
        domain="acme.example",
        roles=ROLES if roles is None else roles,
        source_url=source,
        content=content if content is not None else excerpt,
        page_title=page_title,
        content_truncated=content_truncated,
    )


@pytest.mark.parametrize(
    ("excerpt", "title"),
    [
        ("Morgan Lee is CTO at Acme.", "CTO"),
        ("Alex Chen is Marketing Manager at Acme.", "Marketing Manager"),
        ("Alex Chen is CTO at another company.", "CTO"),
        ("Alex Chen was formerly CTO at Acme.", "CTO"),
        ("Alex Chen is assistant to the CTO at Acme.", "assistant to the CTO"),
        ("In 2008 Alex Chen was CTO at Acme.", "CTO"),
        ("Alex Chen is CFO at Acme. Morgan Lee is CTO at Acme.", "CTO"),
        ("Alex Chen is CTO at Beta. Morgan Lee is CTO at Acme.", "CTO"),
        ("Alex Chen is CFO at Acme. Morgan Lee is CTO at Beta.", "CTO"),
        ("Alex Chen and Morgan Lee hold CTO and CFO roles at Acme.", "CTO"),
        ("Alex Chen is not CTO at Acme.", "CTO"),
        ("Alex Chen is not CTO at Acme. Alex Chen, CTO, Acme.", "CTO"),
        ("Alex Chen is CTO at Acme Labs.", "CTO"),
        ("Alex Chen is CTO at Acme Holdings, parent company of Acme.", "CTO"),
        ("Alex Chen is CTO at ACMECo on acme.example.", "CTO"),
    ],
)
def test_unsupported_or_irrelevant_contact_is_rejected(
    excerpt: str, title: str
) -> None:
    assert grounded(excerpt, title=title) is None


def test_grounded_fields_only_allow_explicit_business_emails_and_profiles() -> None:
    excerpt = "Alex Chen is CTO at Acme. Alex Chen's professional email: Alex@ACME.example."
    finding = grounded(excerpt, email="Alex@ACME.example", linkedin_url=PROFILE)
    assert finding is not None
    assert finding.contact.email == "Alex@acme.example"
    assert finding.contact.linkedin_url is None
    assert finding.contact.verification_status == "PARTIALLY_VERIFIED"
    assert finding.contact.source_urls[0].url == "https://acme.example/team"
    absent = grounded(excerpt, email="alex.chen@acme.example")
    assert absent is not None and absent.contact.email is None
    personal = grounded(
        excerpt + " Alex Chen's email: alex@other.example.", email="alex@other.example"
    )
    assert personal is not None and personal.contact.email is None


@pytest.mark.parametrize(
    "excerpt",
    [
        "Alex Chen is CTO at Acme.",
        "Alex Chen, CTO, Acme.",
        "Acme appointed Alex Chen as CTO. Alex Chen now serves as CTO at Acme.",
        "Morgan Lee is CFO at Acme. Alex Chen is the CTO of Acme.",
    ],
)
def test_employment_requires_a_positive_local_claim(excerpt: str) -> None:
    finding = grounded(excerpt)
    assert finding is not None
    assert (finding.contact.full_name, finding.contact.job_title) == ("Alex Chen", "CTO")
    assert finding.contact.company_name == "Acme"
    assert finding.contact.source_urls[0].description == "Page lists Alex Chen as CTO at Acme."


def test_excerpt_cannot_clip_the_employer_or_negation() -> None:
    assert grounded("Alex Chen is CTO at Acme", content="Alex Chen is CTO at Acme Labs.") is None
    assert grounded("Alex Chen is CTO at Acme", content_truncated=True) is None
    assert grounded(
        "Alex Chen, CTO, Acme",
        content="Alex Chen is not CTO at Acme. Alex Chen, CTO, Acme.",
    ) is None


@pytest.mark.parametrize(
    ("excerpt", "accepted"),
    [
        ("Alex Chen joined Acme in 2019 and currently serves as CTO.", True),
        ("Alex Chen was appointed CTO at Acme in 2022 and still serves as CTO.", True),
        ("Alex Chen has served as CTO at Acme since 2022.", True),
        ("Alex Chen is CTO at Acme since 2022.", True),
        ("Alex Chen, CTO at Acme, previously led Engineering.", True),
        ("Alex Chen was previously CFO at Acme. Alex Chen is CTO at Acme.", True),
        ("Alex Chen is CTO at Acme.", True),
        ("Alex Chen, former CTO until 2024 at Acme.", False),
        ("Acme appointed Alex Chen as CTO.", False),
        ("Acme appointed Alex Chen as CTO in 2022.", False),
        ("Alex Chen was CTO at Acme in 2018. Copyright 2026.", False),
        ("Alex Chen was CTO at Acme. Copyright 2026.", False),
        ("Alex Chen is CTO at Acme. Alex Chen is no longer CTO at Acme.", False),
    ],
)
def test_freshness_uses_the_current_employment_claim(excerpt: str, accepted: bool) -> None:
    finding = grounded(excerpt, page_title="Acme leadership since 1999")
    assert (finding is not None) is accepted


def test_incidental_years_do_not_change_ranking() -> None:
    current = grounded("Alex Chen is CTO at Acme.")
    dated = grounded(
        "Alex Chen is CTO at Acme. Copyright 2026.", page_title="2025 leadership"
    )
    assert current and dated and current.rank == dated.rank


@pytest.mark.parametrize(
    ("target", "title", "matched"),
    [
        ("CTO", "Chief Technology Officer", True),
        ("CTO", "Chief Technology Officer (CTO)", True),
        ("CTO", "Assistant CTO", False),
        ("CTO", "CTO's Executive Assistant", False),
        ("CTO", "Executive Assistant to CTO", False),
        ("CTO", "CTO Advisor", False),
        ("Assistant CTO", "Assistant CTO", True),
        ("VP of Engineering", "VP Engineering", True),
        ("VP Engineering", "Vice President, Engineering", True),
        ("VP Engineering", "SVP of Engineering", False),
        ("VP Engineering", "Head of Engineering", False),
        ("Head of IT", "IT Director", False),
        ("IT Director", "IT Director", True),
        ("COO", "Head of Operations", False),
        ("CTO", "Chief Operating Officer", False),
        ("CTO APAC", "APAC CTO", True),
        ("CTO APAC", "CTO (APAC)", True),
        ("CTO APAC", "CTO EMEA", False),
        ("CTO APAC", "CTO", False),
        ("Global CTO", "Regional CTO, APAC", False),
        ("CTO", "Regional CTO, APAC", True),
        ("C++ Engineer", "C Engineer", False),
    ],
)
def test_title_matching_preserves_scope_and_evidence_title(
    target: str, title: str, matched: bool
) -> None:
    finding = grounded(
        f"Alex Chen is {title} at Acme.",
        title=title,
        roles=[TargetRoleInput(role=target, priority=1, reason="Test relevance")],
    )
    assert (finding is not None) is matched
    if finding:
        assert finding.contact.job_title == title


def test_grounding_uses_canonical_unicode_and_preserves_readable_values() -> None:
    name = normalize("NFD", "José Cruz")
    title = "Directeur qualité"
    excerpt = f"José Cruz is {title} at Acme. José Cruz's email: Jose@ACME.example."
    finding = grounded(
        excerpt, name=name, title=title, content=normalize("NFD", excerpt),
        roles=[TargetRoleInput(role=normalize("NFD", title), priority=1, reason="Quality")],
        email="Jose@acme.example",
    )
    assert finding is not None
    assert finding.contact.full_name == name
    assert finding.contact.job_title == title
    assert finding.contact.email == "Jose@acme.example"
    wrong_local_part = grounded(
        excerpt, name=name, title=title,
        roles=[TargetRoleInput(role=title, priority=1, reason="Quality")],
        email="jose@acme.example",
    )
    assert wrong_local_part is not None and wrong_local_part.contact.email is None


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.example/log%69n",
        "https://acme.example/path%2Fauthwall",
        "https://acme.example/SIGN-IN/",
        "https://acme.example/team?token=",
        "https://acme.example/team?%61ccess_token",
        "https://acme.example/team?x-amz-signature=&utm_source=feed",
    ],
)
def test_evidence_url_rejects_restricted_paths_and_sensitive_keys(url: str) -> None:
    assert public_source_url(url) is None


def test_evidence_url_and_deduplication_key_preserve_resource_identity() -> None:
    url = "https://[2606:4700::1111]:8443/team/?q=a%20b&q=a+b&x&UTM_source=feed"
    assert public_source_url(url) == url
    assert source_url_key(url) == "https://[2606:4700::1111]:8443/team/?q=a%20b&q=a+b&x"
    assert source_url_key("https://acme.example/team") != source_url_key("https://acme.example/team/")
    assert source_url_key("https://acme.example/team?x") != source_url_key("https://acme.example/team?x=")
    assert source_url_key("https://acme.example/team?name=a%20b") != source_url_key(
        "https://acme.example/team?name=a+b"
    )


@pytest.mark.parametrize(
    "evidence_url",
    [
        "https://www.linkedin.com/in/alex.smith",
        "https://www.linkedin.com/in/alex-chen",
        "https://www.linkedin.com:8443/in/alex",
    ],
)
def test_profile_must_match_the_complete_attributed_url(evidence_url: str) -> None:
    finding = grounded(
        f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {evidence_url}.",
        linkedin_url="https://www.linkedin.com/in/alex",
    )
    assert finding is not None and finding.contact.linkedin_url is None


@pytest.mark.parametrize(
    ("details", "expected_email"),
    [
        ("Morgan Lee is CFO at Acme. morgan@acme.example", None),
        ("Email: alex@acme.example", None),
        ("Morgan Lee's email: alex@acme.example", None),
        (
            "Alex Chen's email: alex@acme.example. Morgan Lee's email: morgan@acme.example.",
            "alex@acme.example",
        ),
        ("Alex Chen's email: alex@acme.example. Morgan Lee's email: alex@acme.example.", None),
    ],
)
def test_email_ownership_is_independent_of_employment(
    details: str, expected_email: str | None
) -> None:
    finding = grounded(f"Alex Chen is CTO at Acme. {details}", email="alex@acme.example")
    assert finding is not None
    assert finding.contact.email == expected_email
    assert finding.contact.company_name == "Acme"


@pytest.mark.parametrize(
    ("owner", "expected"),
    [
        ("Alex Chen's LinkedIn profile", "https://www.linkedin.com/in/alex-chen"),
        ("Morgan Lee's LinkedIn profile", None),
        ("LinkedIn profile", None),
    ],
)
def test_linkedin_detail_requires_explicit_ownership(owner: str, expected: str | None) -> None:
    finding = grounded(
        f"Alex Chen is CTO at Acme. {owner}: {PROFILE}", linkedin_url=PROFILE
    )
    assert finding is not None
    assert finding.contact.linkedin_url == expected


@pytest.mark.parametrize(
    ("page_title", "expected"),
    [
        ("Alex Chen - CTO at Acme | LinkedIn", "https://www.linkedin.com/in/alex-chen"),
        ("Alex Chen | LinkedIn", "https://www.linkedin.com/in/alex-chen"),
        ("Morgan Lee | LinkedIn", None),
        ("Morgan Lee on working with Alex Chen | LinkedIn", None),
        (None, None),
    ],
)
def test_fetched_profile_url_requires_owner_title(
    page_title: str | None, expected: str | None
) -> None:
    finding = grounded(
        "Alex Chen is CTO at Acme.",
        source="https://www.linkedin.com/in/alex-chen",
        linkedin_url=PROFILE,
        page_title=page_title,
    )
    assert finding is not None
    assert finding.contact.linkedin_url == expected


def test_profile_page_mention_keeps_employment_and_omits_the_owners_profile() -> None:
    morgan = "https://www.linkedin.com/in/morgan-lee"
    finding = grounded(
        "Morgan Lee is CFO at Acme. Alex Chen is CTO at Acme.",
        source=morgan,
        linkedin_url=morgan,
        page_title="Morgan Lee | LinkedIn",
    )
    assert finding is not None
    assert finding.contact.linkedin_url is None
    assert finding.contact.source_urls[0].url == morgan


def test_conflicting_canonical_profile_labels_override_matching_page_title() -> None:
    canonical = "https://www.linkedin.com/in/alex-chen"
    finding = grounded(
        f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {canonical}. "
        f"Morgan Lee's LinkedIn profile: {PROFILE}.",
        source=canonical,
        linkedin_url=canonical,
        page_title="Alex Chen | LinkedIn",
    )
    assert finding is not None
    assert finding.contact.linkedin_url is None


def test_ranking_uses_role_priority_and_first_party_source_and_deduplicates_profiles() -> (
    None
):
    official = grounded(
        f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {PROFILE}",
        linkedin_url=PROFILE,
    )
    same_profile = "https://www.linkedin.com/in/alex-chen"
    secondary = grounded(
        f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {same_profile}",
        source="https://conference.example/speaker",
        linkedin_url=same_profile,
    )
    namesake = grounded(
        "Alex Chen is VP of Engineering at Acme.",
        title="VP of Engineering",
        source="https://department.example/leadership",
    )
    assert official and secondary and namesake
    ranked = rank_and_deduplicate([namesake, secondary, official], limit=2)
    assert [contact.job_title for contact in ranked] == ["CTO", "VP of Engineering"]
    assert ranked[0].linkedin_url == same_profile
    assert [source.url for source in ranked[0].source_urls] == [
        "https://acme.example/team",
        "https://conference.example/speaker",
    ]


def identity_observation(
    path: str, *, name: str = "Alex Chen", profile: str | None = None,
    email: str | None = None,
) -> RankedContact:
    excerpt = f"{name} is CTO at Acme."
    if profile:
        excerpt += f" {name}'s LinkedIn profile: {profile}."
    if email:
        excerpt += f" {name}'s email: {email}."
    finding = grounded(
        excerpt, name=name, source=f"https://acme.example/{path}",
        linkedin_url=profile, email=email,
    )
    assert finding is not None
    return finding


@pytest.mark.parametrize("conflicting", [False, True])
def test_email_bridge_requires_compatible_profiles(conflicting: bool) -> None:
    first_profile = "https://www.linkedin.com/in/alex-one"
    second_profile = "https://www.linkedin.com/in/alex-two"
    email = "alex@acme.example"
    a = identity_observation("a", profile=first_profile)
    b = identity_observation("b", profile=second_profile if conflicting else None, email=email)
    bridge = identity_observation("c", profile=first_profile, email=email)
    for observations in permutations((a, b, bridge)):
        saved = rank_and_deduplicate(list(observations), limit=10)
        assert saved[0].linkedin_url == first_profile
        assert [source.url.rsplit("/", 1)[1] for source in saved[0].source_urls] == (
            ["a", "c"] if conflicting else ["a", "b", "c"]
        )
        if conflicting:
            assert len(saved) == 2
            assert saved[1].linkedin_url == second_profile
            assert [source.url for source in saved[1].source_urls] == ["https://acme.example/b"]
            assert [contact.email for contact in saved] == [None, None]
        else:
            assert len(saved) == 1
            assert saved[0].email == email


@pytest.mark.parametrize(
    ("profile", "email"),
    [(None, "shared@acme.example"), (PROFILE, None)],
)
def test_shared_identifier_does_not_combine_different_people(
    profile: str | None, email: str | None
) -> None:
    a = identity_observation("a", profile=profile, email=email)
    b = identity_observation("b", name="Morgan Lee", profile=profile, email=email)
    saved = rank_and_deduplicate([b, a], limit=10)
    assert [person.full_name for person in saved] == ["Alex Chen", "Morgan Lee"]
    assert all(person.email is None and person.linkedin_url is None for person in saved)
    assert [person.source_urls[0].url for person in saved] == [
        "https://acme.example/a", "https://acme.example/b"
    ]


def test_same_profile_with_multiple_addresses_omits_the_unresolved_email() -> None:
    a = identity_observation("a", profile=PROFILE, email="alex@acme.example")
    b = identity_observation("b", profile=PROFILE, email="alex.chen@acme.example")
    (saved,) = rank_and_deduplicate([b, a], limit=10)
    assert saved.email is None
    assert saved.linkedin_url == "https://www.linkedin.com/in/alex-chen"
    assert [source.url for source in saved.source_urls] == [
        "https://acme.example/a", "https://acme.example/b"
    ]


def test_same_profile_accepts_case_variant_of_the_same_name() -> None:
    a = identity_observation("a", profile=PROFILE)
    b = identity_observation("b", name="ALEX CHEN", profile=PROFILE)
    (saved,) = rank_and_deduplicate([b, a], limit=10)
    assert saved.full_name == "Alex Chen"
    assert saved.linkedin_url == "https://www.linkedin.com/in/alex-chen"
    assert [source.url for source in saved.source_urls] == [
        "https://acme.example/a", "https://acme.example/b"
    ]


def test_equal_rank_and_source_have_a_stable_representative() -> None:
    excerpt = f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {PROFILE}."
    a = grounded(excerpt, linkedin_url=PROFILE)
    b = grounded(excerpt, name="ALEX CHEN", linkedin_url=PROFILE)
    assert a and b
    forward = rank_and_deduplicate([a, b], limit=10)
    backward = rank_and_deduplicate([b, a], limit=10)
    assert forward == backward
    assert forward[0].full_name == "ALEX CHEN"


def test_equal_evidence_conflicting_emails_are_omitted_in_every_order() -> None:
    other = "alex.chen@acme.example"
    first = "alex@acme.example"
    excerpt = (
        f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {PROFILE}. "
        f"Alex Chen's email: {first}. Alex Chen's email: {other}."
    )
    a = grounded(excerpt, linkedin_url=PROFILE, email=first)
    b = grounded(excerpt, linkedin_url=PROFILE, email=other)
    no_email = grounded(excerpt)
    assert a and b and no_email
    assert a.contact.email == first and b.contact.email == other
    for order in permutations((a, b, no_email)):
        (saved,) = rank_and_deduplicate(list(order), limit=10)
        assert saved.email is None
        assert saved.linkedin_url == "https://www.linkedin.com/in/alex-chen"
        assert [source.url for source in saved.source_urls] == ["https://acme.example/team"]


def test_equally_attributed_profiles_in_one_excerpt_are_omitted() -> None:
    other = "https://www.linkedin.com/in/alex-two"
    excerpt = (
        f"Alex Chen is CTO at Acme. Alex Chen's LinkedIn profile: {PROFILE}. "
        f"Alex Chen's LinkedIn profile: {other}."
    )
    a = grounded(excerpt, linkedin_url=PROFILE)
    b = grounded(excerpt, linkedin_url=other)
    assert a and b
    assert a.contact.linkedin_url is b.contact.linkedin_url is None
    for order in permutations((a, b)):
        (saved,) = rank_and_deduplicate(list(order), limit=10)
        assert saved.linkedin_url is None
        assert saved.full_name == "Alex Chen"
        assert [source.url for source in saved.source_urls] == ["https://acme.example/team"]


def engine(*, settings: Settings | None = None):
    session = MagicMock(spec=AsyncSession)
    search, fetch, extraction = (
        SimpleNamespace(**{key: AsyncMock()})
        for key in ("search", "fetch", "generate_structured")
    )
    service = EngagementContactDiscoveryService(
        session,
        search=search,
        fetch=fetch,
        extraction=extraction,
        settings=settings,
    )
    return service, search.search, fetch.fetch, extraction.generate_structured


def strategy_context(target_roles):
    exploration_id = uuid4()
    company = SimpleNamespace(name="Acme", domain="acme.example", website=None, industry="Software")
    observation = SimpleNamespace(
        company=company,
        run=SimpleNamespace(exploration_id=exploration_id),
        id=uuid4(),
    )
    target = SimpleNamespace(
        exploration_company=observation,
        engagement_run=SimpleNamespace(
            engagement=SimpleNamespace(exploration_id=exploration_id, name="Campaign")
        ),
        hypothesis_associations=[],
    )
    return SimpleNamespace(
        engagement_target=target,
        hypothesis_associations=[],
        target_roles=target_roles,
        name="Strategy",
        value_proposition="A value proposition",
        outreach_angle="An outreach angle",
    )


@pytest.mark.parametrize(
    "roles",
    [
        None,
        [],
        [{"role": "   ", "priority": 1, "reason": " "}],
        [{"role": "— / +", "priority": 1, "reason": "No usable title"}],
    ],
)
def test_context_rejects_strategies_without_usable_target_roles(roles) -> None:
    with pytest.raises(ContactDiscoveryTargetRolesRequiredError):
        _project_context(strategy_context(roles))


def test_context_ignores_blank_entries_when_a_valid_role_exists() -> None:
    context = _project_context(
        strategy_context(
            [
                {"role": "   ", "priority": 1, "reason": " "},
                {"role": "---", "priority": 1, "reason": "No usable title"},
                {"role": "CTO", "priority": 2, "reason": "Technical decisions"},
                {"role": "VP, R&D", "priority": 3, "reason": "Technical decisions"},
            ]
        )
    )
    assert [role.role for role in context.roles] == ["CTO", "VP, R&D"]


def test_context_accepts_equivalent_company_domain_spelling() -> None:
    strategy = strategy_context([{"role": "CTO", "priority": 1, "reason": "Architecture"}])
    strategy.engagement_target.exploration_company.company.domain = "WWW.ACME.example."
    assert _project_context(strategy).domain == "acme.example"


@pytest.mark.asyncio
async def test_ineligible_discovery_stops_before_any_external_provider_call() -> None:
    service, search, fetch, llm = engine()
    strategy_id, run_id = uuid4(), uuid4()

    class Session:
        @asynccontextmanager
        async def begin(self):
            yield

    service._session = Session()  # type: ignore[assignment]

    class Contacts:
        async def get_discovery_run(self, _run_id):
            return SimpleNamespace(
                id=run_id,
                engagement_strategy_id=strategy_id,
                status="QUEUED",
            )

        async def has_contacts(self, _run_id):
            return False

    class Strategies:
        async def get_discovery_context(self, _strategy_id):
            strategy = strategy_context([{"role": "---", "priority": 1, "reason": "Unusable"}])
            strategy.status = "APPROVED"
            return strategy

    service._contacts = Contacts()  # type: ignore[assignment]
    service._strategies = Strategies()  # type: ignore[assignment]

    with pytest.raises(ContactDiscoveryTargetRolesRequiredError):
        await service.discover_contacts_for_strategy(strategy_id, run_id)
    search.assert_not_awaited()
    fetch.assert_not_awaited()
    llm.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_and_extraction_are_bounded_and_require_body_evidence() -> None:
    service, search, fetch, llm = engine(
        settings=Settings(
            contact_discovery_max_queries=1,
            contact_discovery_results_per_query=2,
            contact_discovery_max_candidates=1,
        )
    )
    url = "https://acme.example/team"
    search.return_value = SearchResponse(
        results=[
            SearchResult(
                url=url, title="Leadership", snippet="An untrusted search snippet."
            ),
            SearchResult(url="https://other.example/team", title="Directory"),
            SearchResult(url="https://third.example/team", title="Directory"),
        ]
    )
    page_text = "Alex Chen is CTO at Acme."
    fetch.return_value = WebPage(url=url, content=page_text)
    llm.return_value = {
        "contacts": [
            {
                "full_name": "Alex Chen",
                "job_title": "CTO",
                "excerpt": "Alex Chen, CTO at Acme",
            },
        ]
    }

    assert await service._discover(CONTEXT) == []
    search.assert_awaited_once_with(
        '"Acme" "Chief Technology Officer" acme.example leadership', limit=2
    )
    fetch.assert_awaited_once_with(url)
    prompt = json.loads(llm.await_args.kwargs["user_prompt"])
    assert llm.await_args.kwargs["response_model"] is ContactFindings
    assert prompt == {
        "target": {"campaign": "Integration"},
        "public_page": page_text,
        "max_contacts": 1,
    }


@pytest.mark.parametrize("first_page_grounded", [False, True])
@pytest.mark.asyncio
async def test_raw_rows_do_not_use_the_next_page_budget(first_page_grounded: bool) -> None:
    service, search, fetch, llm = engine(settings=Settings(
        contact_discovery_max_queries=1,
        contact_discovery_results_per_query=3,
        contact_discovery_max_candidates=2,
        contact_discovery_max_contacts=1,
    ))
    first, second, overflow = [f"https://acme.example/{label}" for label in ("z", "a", "overflow")]
    search.return_value = SearchResponse(results=[
        SearchResult(url=url, title="Team") for url in (first, second, overflow)
    ])
    excerpt = "Alex Chen is CTO at Acme."
    fetch.side_effect = [
        WebPage(url=first, content=excerpt if first_page_grounded else "Morgan is CTO at Acme."),
        WebPage(url=second, content=excerpt),
    ]
    row = {"full_name": "Alex Chen", "job_title": "CTO", "excerpt": excerpt}
    llm.side_effect = [{"contacts": [row, row]}, {"contacts": [row]}]

    accepted = await service._discover(CONTEXT)
    assert [item.contact.source_urls[0].url for item in accepted] == (
        [first, first, second] if first_page_grounded else [second]
    )
    (saved,) = rank_and_deduplicate(accepted, limit=service._settings.contact_discovery_max_contacts)
    assert saved.full_name == "Alex Chen"
    assert [source.url for source in saved.source_urls] == [second]
    assert search.await_count == 1
    assert [call.args[0] for call in fetch.await_args_list] == [first, second]
    assert [
        json.loads(call.kwargs["user_prompt"])["max_contacts"] for call in llm.await_args_list
    ] == [2, 2]


@pytest.mark.asyncio
async def test_tight_page_limit_rotates_across_role_queries() -> None:
    service, search, fetch, llm = engine(settings=Settings(
        contact_discovery_max_queries=2,
        contact_discovery_results_per_query=4,
        web_search_max_results=3,
        web_search_max_total_results=2,
        contact_discovery_max_candidates=3,
    ))
    first, excess, second = [f"https://acme.example/{label}" for label in ("cto", "cto2", "vp")]
    search.side_effect = [
        SearchResponse(results=[SearchResult(url=url, title="Team") for url in (first, excess)]),
        SearchResponse(results=[SearchResult(url=url, title="Team") for url in (
            f"{first}?utm_source=feed", second
        )]),
    ]
    fetch.side_effect = [WebPage(url=url, content="Team") for url in (first, second)]
    llm.return_value = {"contacts": []}
    assert await service._discover(CONTEXT) == []
    assert [call.args[0] for call in search.await_args_list] == [
        '"Acme" "Chief Technology Officer" acme.example leadership',
        '"Acme" "VP of Engineering" acme.example leadership',
    ]
    assert [call.kwargs["limit"] for call in search.await_args_list] == [3, 3]
    assert [call.args[0] for call in fetch.await_args_list] == [first, second]
    assert llm.await_count == 2


@pytest.mark.asyncio
async def test_final_source_provenance_is_separate_from_its_deduplication_key() -> None:
    service, search, fetch, llm = engine(settings=Settings(
        contact_discovery_max_queries=1,
        contact_discovery_results_per_query=5,
        contact_discovery_max_candidates=5,
    ))
    requested = [f"https://acme.example/result-{number}" for number in range(4)]
    search.return_value = SearchResponse(results=[
        SearchResult(url=url, title="Team")
        for url in (*requested, "https://acme.example/team?token=")
    ])
    excerpt = "Alex Chen is CTO at Acme."
    expected = [
        "https://[2606:4700::1111]/team?q=A%20B&utm_source=directory",
        "https://[2606:4700::1111]/team/?q=A%20B",
    ]
    final_urls = (
        expected[0], "https://[2606:4700::1111]/team?q=A%20B&utm_source=search",
        expected[1], "https://acme.example/log%69n",
    )
    fetch.side_effect = [
        WebPage(url=url, final_url=final, content=excerpt)
        for url, final in zip(requested, final_urls, strict=True)
    ]
    llm.return_value = {"contacts": [
        {"full_name": "Alex Chen", "job_title": "CTO", "excerpt": excerpt},
    ]}

    accepted = await service._discover(CONTEXT)
    assert [item.contact.source_urls[0].url for item in accepted] == expected
    assert [call.args[0] for call in fetch.await_args_list] == requested
    assert search.await_count == 1
    assert llm.await_count == 2


@pytest.mark.asyncio
async def test_zero_results_and_source_access_errors_can_complete_without_contacts() -> (
    None
):
    service, search, fetch, llm = engine()
    assert await service._discover(_Context("Acme", None, [], {})) == []
    search.assert_not_awaited()
    search.return_value = SearchResponse(
        results=[
            SearchResult(url="https://directory.example/profile", title="Restricted"),
            SearchResult(
                url="https://directory.example/profile?utm_source=search",
                title="Duplicate",
            ),
            SearchResult(url="https://directory.example/login", title="Login"),
        ]
    )
    fetch.side_effect = WebFetchHttpError(403)
    assert await service._discover(CONTEXT) == []
    fetch.assert_awaited_once_with("https://directory.example/profile")
    llm.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_timeout_and_invalid_extraction_fail_discovery() -> None:
    service, search, fetch, llm = engine()
    search.side_effect = TimeoutError
    with pytest.raises(WebSearchTimeoutError):
        await service._discover(CONTEXT)
    fetch.assert_not_awaited()

    search.side_effect = None
    url = "https://acme.example/team"
    search.return_value = SearchResponse(
        results=[SearchResult(url=url, title="Leadership")]
    )
    fetch.side_effect = WebFetchHttpError(503)
    with pytest.raises(WebFetchHttpError):
        await service._discover(CONTEXT)
    fetch.side_effect = None
    fetch.return_value = WebPage(url=url, content="Alex Chen is CTO at Acme.")
    llm.return_value = {"contacts": [{"full_name": "Alex Chen"}]}
    with pytest.raises(
        EngagementValidationError, match="Invalid Contact Discovery extraction"
    ):
        await service._discover(CONTEXT)
    llm.side_effect = LLMRateLimitError("Extraction provider unavailable")
    with pytest.raises(LLMRateLimitError):
        await service._discover(CONTEXT)
