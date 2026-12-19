"""FastAPI dependencies for application services."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.db.session import get_session
from virtual_company.llm import (
    InstrumentedLLMProvider,
    LLMProvider,
    LLMRegistry,
    LLMRole,
)
from virtual_company.services import (
    CampaignService,
    EngagementService,
    ExplorationService,
    ResearchCompanyService,
    ResearchEvidenceService,
    ResearchResultsService,
    ResearchService,
    WorkflowAvailabilityService,
    create_configured_obligation_generator,
)
from virtual_company.services.engagement_contact import EngagementContactService
from virtual_company.services.engagement_outreach_generation import (
    EngagementOutreachGenerationService,
    create_configured_engagement_outreach_generation_service,
)
from virtual_company.tools import (
    WebFetchTool,
    WebSearchTool,
    create_web_fetch_tool,
    create_web_search_tool,
)
from virtual_company.workflows.research import ResearchWorkflow

SessionDependency = Annotated[AsyncSession, Depends(get_session)]


def get_campaign_service(session: SessionDependency) -> CampaignService:
    """Build a campaign service for the current request."""
    return CampaignService(session)


def get_engagement_service(session: SessionDependency) -> EngagementService:
    """Build the Engagement Campaign service for the current request."""
    return EngagementService(session)


def get_engagement_contact_service(
    session: SessionDependency,
) -> EngagementContactService:
    """Build the Contact Discovery application service for this request."""
    return EngagementContactService(session)


def get_engagement_outreach_generation_service(
    session: SessionDependency,
) -> EngagementOutreachGenerationService:
    """Build the configured synchronous Outreach Generation service."""
    return create_configured_engagement_outreach_generation_service(session)


def get_exploration_service(session: SessionDependency) -> ExplorationService:
    """Build an Exploration service for the current request."""
    return ExplorationService(session, create_configured_obligation_generator())


def get_research_company_service(session: SessionDependency) -> ResearchCompanyService:
    """Build a company service for the current request."""
    return ResearchCompanyService(session)


def get_research_evidence_service(
    session: SessionDependency,
) -> ResearchEvidenceService:
    """Build an evidence service for the current request."""
    return ResearchEvidenceService(session)


def get_research_service(session: SessionDependency) -> ResearchService:
    """Build the persistence service used by the research workflow."""
    return ResearchService(session)


def get_research_results_service(
    session: SessionDependency,
) -> ResearchResultsService:
    """Build the product-facing research results service."""
    return ResearchResultsService(session)


def get_workflow_availability_service(
    session: SessionDependency,
) -> WorkflowAvailabilityService:
    """Build the service that evaluates workflow creation availability."""
    return WorkflowAvailabilityService(session)


def get_llm_provider() -> LLMProvider:
    """Build the configured research-role LLM provider."""
    return InstrumentedLLMProvider(LLMRegistry().for_role(LLMRole.RESEARCH))


def get_extraction_llm_provider() -> LLMProvider:
    """Build the configured extraction-role LLM provider."""
    return InstrumentedLLMProvider(LLMRegistry().for_role(LLMRole.EXTRACTION))


def get_source_ranking_llm_provider() -> LLMProvider:
    """Build the configured Research source ranking provider."""
    return InstrumentedLLMProvider(
        LLMRegistry().for_role(LLMRole.RESEARCH_SOURCE_RANKING)
    )


def get_qualification_fact_extraction_llm_provider() -> LLMProvider:
    """Build the configured research qualification fact extraction provider."""
    return InstrumentedLLMProvider(
        LLMRegistry().for_role(LLMRole.QUALIFICATION_FACT_EXTRACTION)
    )


def get_web_search_tool() -> WebSearchTool:
    """Build the single web-search provider selected by application configuration."""
    return create_web_search_tool()


def get_web_fetch_tool() -> WebFetchTool:
    """Build the configured safe web-page fetch implementation."""
    return create_web_fetch_tool()


def get_research_workflow(session: SessionDependency) -> ResearchWorkflow:
    """Build a request-scoped research workflow with its dependencies."""
    return ResearchWorkflow(
        campaigns=CampaignService(session),
        research=ResearchService(session),
        research_llm=get_llm_provider(),
        source_ranking_llm=get_source_ranking_llm_provider(),
        extraction_llm=get_extraction_llm_provider(),
        qualification_llm=get_qualification_fact_extraction_llm_provider(),
        web_search=get_web_search_tool(),
        web_fetch=get_web_fetch_tool(),
    )
