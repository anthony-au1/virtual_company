"""Grounding, ranking, and provider bounds for Contact Discovery."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.config import Settings
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import TargetRoleInput
from virtual_company.llm import LLMRateLimitError
from virtual_company.services.engagement_contact_discovery import (
    EngagementContactDiscoveryService,
    _Context,
    _project_context,
)
from virtual_company.services.engagement_contact_matching import (
    ground_contact,
    rank_and_deduplicate,
)
from virtual_company.tools.web_fetch import WebFetchHttpError, WebPage
from virtual_company.tools.web_search import (
    SearchResponse,
    SearchResult,
    WebSearchTimeoutError,
)
from virtual_company.workflows.engagement.schemas import ContactFinding, ContactFindings

ROLES = [
    TargetRoleInput(role="Chief Technology Officer", priority=1, reason="Architecture"),
    TargetRoleInput(role="VP of Engineering", priority=2, reason="Platform"),
]
CONTEXT = _Context("Acme", "acme.example", ROLES, {"campaign": "Integration"})
PROFILE = "https://au.linkedin.com/in/alex-chen?utm_source=directory"


def grounded(
    excerpt,
    *,
    name="Alex Chen",
    title="CTO",
    source="https://acme.example/team",
    **fields,
):
    return ground_contact(
        ContactFinding(full_name=name, job_title=title, excerpt=excerpt, **fields),
        company_name="Acme",
        domain="acme.example",
        roles=ROLES,
        source_url=source,
        content=excerpt,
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
    ],
)
def test_unsupported_or_irrelevant_contact_is_rejected(
    excerpt: str, title: str
) -> None:
    assert grounded(excerpt, title=title) is None


def test_grounded_fields_only_allow_explicit_business_emails_and_profiles() -> None:
    excerpt = "Alex Chen is CTO at Acme. Professional email: Alex@ACME.example."
    finding = grounded(excerpt, email="Alex@ACME.example", linkedin_url=PROFILE)
    assert finding is not None
    assert finding.contact.email == "Alex@acme.example"
    assert finding.contact.linkedin_url is None
    assert finding.contact.verification_status == "PARTIALLY_VERIFIED"
    assert finding.contact.source_urls[0].url == "https://acme.example/team"
    absent = grounded(excerpt, email="alex.chen@acme.example")
    assert absent is not None and absent.contact.email is None
    personal = grounded(
        excerpt + " Personal email: alex@other.example.", email="alex@other.example"
    )
    assert personal is not None and personal.contact.email is None


def test_ranking_uses_role_priority_and_first_party_source_and_deduplicates_profiles() -> (
    None
):
    official = grounded(
        f"Alex Chen is CTO at Acme. Profile: {PROFILE}", linkedin_url=PROFILE
    )
    same_profile = "https://www.linkedin.com/in/alex-chen"
    secondary = grounded(
        f"Alex Chen is CTO at Acme. Profile: {same_profile}",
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
    [None, [], [{"role": "   ", "priority": 1, "reason": " "}]],
)
def test_context_rejects_strategies_without_usable_target_roles(roles) -> None:
    with pytest.raises(ContactDiscoveryTargetRolesRequiredError):
        _project_context(strategy_context(roles))


def test_context_ignores_blank_entries_when_a_valid_role_exists() -> None:
    context = _project_context(
        strategy_context(
            [
                {"role": "   ", "priority": 1, "reason": " "},
                {"role": "CTO", "priority": 2, "reason": "Technical decisions"},
            ]
        )
    )
    assert [role.role for role in context.roles] == ["CTO"]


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
            strategy = strategy_context([])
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
