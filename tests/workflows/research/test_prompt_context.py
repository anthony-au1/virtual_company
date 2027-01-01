"""Research prompts omit only the application-owned context identifiers."""

import json
from uuid import UUID

import pytest

from virtual_company.domain.research.criteria import CompanySizeCriteria
from virtual_company.domain.research.qualification import (
    CriterionQualification,
    QualificationStatus,
)
from virtual_company.tools.web_fetch import WebPage
from virtual_company.tools.web_search import SearchResult
from virtual_company.workflows.research import prompts
from virtual_company.workflows.research.models import (
    AggregatedCompanyCandidate,
    CampaignCriteria,
    ResearchCompany,
)


@pytest.mark.parametrize(
    "builder",
    [
        "search_query_user_prompt",
        "extract_company_candidates_user_prompt",
        "rank_company_candidates_user_prompt",
        "company_query_user_prompt",
        "followup_company_query_user_prompt",
        "validate_company_page_attribution_user_prompt",
        "extract_company_evidence_user_prompt",
    ],
)
def test_prompt_omits_only_context_ids(builder: str) -> None:
    campaign = CampaignCriteria(
        id=UUID(int=1),
        name="Research café",
        description="Find commercial platforms.",
        target_market="Australia",
        industry="Payments",
        keywords=["invoicing", "reporting"],
        company_size=CompanySizeCriteria(min=10, max=200),
        target_count=5,
        max_companies_to_research=8,
    )
    company = ResearchCompany(
        id=UUID(int=2),
        name="Example",
        domain="example.com",
        website="https://example.com",
    )
    url = f"https://example.com/report/{company.id}"
    excerpt = f"External record {campaign.id}\nSecond line."
    result = SearchResult(title="Report", url=url, snippet=excerpt)
    page = WebPage(
        url=url,
        final_url=f"{url}/final",
        title="Report",
        content=excerpt,
        content_type="text/html",
        truncated=True,
    )
    candidate = AggregatedCompanyCandidate(
        name=company.name,
        domain=company.domain,
        website=company.website,
        mention_count=2,
        supporting_urls=[url],
        supporting_results=[result],
    )
    targets = [
        CriterionQualification(
            "keyword", "invoicing", QualificationStatus.UNKNOWN, [], "Needs evidence"
        )
    ]
    campaign_json = campaign.model_dump_json()
    company_json = company.model_dump_json()
    criteria = f"Campaign criteria:\n{campaign_json}"
    company_block = f"Company:\n{company_json}"
    page_block = f"Page:\n{json.dumps(page.model_dump())}"
    targets_json = json.dumps(
        [{"criterion": "keyword", "subject": "invoicing", "status": "UNKNOWN"}]
    )

    match builder:
        case "search_query_user_prompt":
            actual = prompts.search_query_user_prompt(campaign)
            previous = criteria
        case "extract_company_candidates_user_prompt":
            actual = prompts.extract_company_candidates_user_prompt(campaign, result)
            previous = (
                f"{criteria}\n\nSearch result:\n{json.dumps(result.model_dump())}"
            )
        case "rank_company_candidates_user_prompt":
            actual = prompts.rank_company_candidates_user_prompt(
                campaign, [candidate], 3
            )
            provenance = {
                "sources": [{"source_id": "source_1", **result.model_dump()}],
                "candidates": [
                    {
                        **candidate.model_dump(exclude={"supporting_results"}),
                        "supporting_source_ids": ["source_1"],
                    }
                ],
            }
            previous = (
                f"{criteria}\n\nDiscovery candidate limit: 3\n\n"
                f"Aggregated company candidates and shared sources:\n{json.dumps(provenance)}"
            )
        case "company_query_user_prompt":
            actual = prompts.company_query_user_prompt(
                campaign, company, targets, query_count=2
            )
            previous = (
                "Generate exactly 2 distinct search queries when useful coverage allows. "
                "Keep every query at or below 256 characters.\n\n"
                f"{criteria}\n\nCompany context:\n{company_json}\n\n"
                f"Evidence targets:\n{targets_json}"
            )
        case "followup_company_query_user_prompt":
            actual = prompts.followup_company_query_user_prompt(
                campaign,
                company,
                targets,
                query_count=2,
                attempted_queries=["Example reporting"],
                attempted_strategy_focuses=["product pages"],
            )
            previous = (
                "Generate exactly 2 distinct follow-up search queries when useful coverage "
                "allows. Keep every query at or below 256 characters.\n\n"
                f"{company_block}\n\nCampaign context:\n{campaign_json}\n\n"
                f"Unresolved criteria:\n{targets_json}\n\nPrevious queries attempted:\n"
                '["Example reporting"]\n\nPrevious search strategy focuses:\n["product pages"]'
            )
        case "validate_company_page_attribution_user_prompt":
            actual = prompts.validate_company_page_attribution_user_prompt(
                company, page
            )
            previous = f"{company_block}\n\n{page_block}"
        case "extract_company_evidence_user_prompt":
            actual = prompts.extract_company_evidence_user_prompt(
                campaign, company, page
            )
            previous = f"{criteria}\n\n{company_block}\n\n{page_block}"
        case _:
            pytest.fail(f"Missing fixture for {builder}")

    expected = previous
    for serialized in (campaign_json, company_json):
        fields = json.loads(serialized)
        del fields["id"]
        expected = expected.replace(
            serialized, json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
        )
    assert actual == expected
    assert campaign.model_dump_json() == campaign_json
    assert company.model_dump_json() == company_json
