"""Pydantic models exposed by the HTTP API."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from virtual_company.domain.engagement.contracts import (
    DEFAULT_ENGAGEMENT_STRATEGIES,
    ContactDiscoveryRunStatus,
    EngagementRunStatus,
    EngagementStrategyStatus,
    OutreachChannel,
    OutreachMessageType,
    VerificationStatus,
)
from virtual_company.domain.engagement.dtos import (
    EngagementCreate,
    EngagementRunTargetCreate,
    EngagementUpdate,
)
from virtual_company.domain.exploration.run import ExplorationRunStatus
from virtual_company.domain.research.criteria import (
    CompanySizeCriteria,
)
from virtual_company.domain.research.qualification import (
    QualificationStatus,
)
from virtual_company.repositories.dtos import CampaignCreate, CampaignUpdate


class CompanyQualificationStatus(StrEnum):
    """Stable public OpenAPI enum for Research company qualification status."""

    QUALIFIED = "QUALIFIED"
    NOT_QUALIFIED = "NOT_QUALIFIED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class CampaignCreateRequest(CampaignCreate):
    """Request body for creating a campaign."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=255)
    target_count: int
    description: str | None = None
    target_market: str | None = Field(default=None, max_length=255)
    industry: str | None = Field(default=None, max_length=255)
    keywords: list[str] = Field(default_factory=list)
    company_size: CompanySizeCriteria | None = None


class CampaignUpdateRequest(CampaignUpdate):
    """Request body for partially updating a campaign."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    target_count: int | None = None
    description: str | None = None
    target_market: str | None = Field(default=None, max_length=255)
    industry: str | None = Field(default=None, max_length=255)
    keywords: list[str] | None = None
    company_size: CompanySizeCriteria | None = None
    max_companies_to_research: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> CampaignUpdateRequest:
        """Prevent PATCH from clearing non-nullable database fields."""
        for field_name in {
            "name",
            "target_count",
            "keywords",
        } & self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class ExplorationCreateRequest(BaseModel):
    """Client supplied fields for creating an Exploration."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=255)
    business_context: str
    max_obligations: int = Field(default=10, ge=1, le=20)


class ExplorationUpdateRequest(BaseModel):
    """Editable Exploration fields accepted by PATCH."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    business_context: str | None = None
    max_obligations: int | None = Field(default=None, ge=1, le=20)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> ExplorationUpdateRequest:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        if (
            "business_context" in self.model_fields_set
            and self.business_context is None
        ):
            raise ValueError("business_context cannot be null")
        if "max_obligations" in self.model_fields_set and self.max_obligations is None:
            raise ValueError("max_obligations cannot be null")
        return self


class EngagementCreateRequest(EngagementCreate):
    """Request body for creating an Engagement Campaign."""


class EngagementUpdateRequest(EngagementUpdate):
    """Editable Engagement Campaign fields accepted by PATCH."""


class EngagementResponse(BaseModel):
    """Engagement Campaign data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    exploration_id: UUID
    exploration: ExplorationReferenceResponse
    run_count: int = 0
    created_at: datetime
    updated_at: datetime


class ExplorationReferenceResponse(BaseModel):
    id: UUID
    name: str


class EngagementCollectionResponse(BaseModel):
    items: list[EngagementResponse]
    total: int
    limit: int
    offset: int


class WorkflowAvailabilityResponse(BaseModel):
    """Workflow availability flags returned by the cross-workflow endpoint."""

    research: bool
    exploration: bool
    engagement: bool


class EngagementRunCreateRequest(BaseModel):
    """Request body for creating an Engagement Run under a Campaign."""

    model_config = ConfigDict(extra="forbid")

    targets: list[EngagementRunTargetCreate] = Field(min_length=1, max_length=1)
    max_strategies: StrictInt = DEFAULT_ENGAGEMENT_STRATEGIES


class EngagementRunResponse(BaseModel):
    """Engagement Run data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    engagement_id: UUID
    max_strategies: int
    status: EngagementRunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime


class EngagementRunTargetResponse(BaseModel):
    """Target created as part of an Engagement Run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_company_id: UUID


class EngagementRunCreatedResponse(EngagementRunResponse):
    """New Run response including its created target collection."""

    targets: list[EngagementRunTargetResponse]


class EngagementRunTargetSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_company_id: UUID
    company_id: UUID
    company_name: str


class EngagementRunTargetDetailResponse(EngagementRunTargetSummaryResponse):
    model_config = ConfigDict(from_attributes=True)

    hypotheses: list[EngagementRunSelectedHypothesisResponse]


class EngagementRunSummaryResponse(EngagementRunResponse):
    model_config = ConfigDict(from_attributes=True)

    engagement_name: str
    exploration_id: UUID
    exploration_name: str
    source_exploration_run_id: UUID
    source_exploration_run_status: ExplorationRunStatus
    source_exploration_run_started_at: datetime
    source_exploration_run_completed_at: datetime | None
    target_companies: list[EngagementRunTargetSummaryResponse]
    selected_hypothesis_count: int
    generated_strategy_count: int


class EngagementRunDetailResponse(EngagementRunResponse):
    model_config = ConfigDict(from_attributes=True)

    engagement_name: str
    exploration_id: UUID
    exploration_name: str
    source_exploration_run_id: UUID
    source_exploration_run_status: ExplorationRunStatus
    source_exploration_run_started_at: datetime
    source_exploration_run_completed_at: datetime | None
    selected_hypothesis_count: int
    generated_strategy_count: int
    targets: list[EngagementRunTargetDetailResponse]


class EngagementRunSelectedHypothesisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    statement: str


class EngagementRunCollectionResponse(BaseModel):
    items: list[EngagementRunSummaryResponse]
    total: int
    limit: int
    offset: int


class EngagementStrategyTargetRoleResponse(BaseModel):
    """One role proposed for an Engagement Strategy."""

    role: str
    priority: StrictInt
    reason: str


class EngagementStrategyHypothesisResponse(BaseModel):
    """Selected Exploration Hypothesis associated with a Strategy."""

    id: UUID
    statement: str


class EngagementStrategyResponse(BaseModel):
    """Public Strategy representation for Run list, detail, and decisions."""

    id: UUID
    engagement_target_id: UUID
    status: EngagementStrategyStatus
    name: str
    value_proposition: str
    outreach_angle: str
    target_roles: list[EngagementStrategyTargetRoleResponse]
    reasoning: str | None
    hypotheses: list[EngagementStrategyHypothesisResponse]
    created_at: datetime
    updated_at: datetime


class ContactDiscoveryRunResponse(BaseModel):
    """Public Contact Discovery Run status and lifecycle fields."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    engagement_strategy_id: UUID
    status: ContactDiscoveryRunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    workflow_execution_id: UUID | None = None


class ContactDiscoveryRunDetailResponse(ContactDiscoveryRunResponse):
    pass


class ContactDiscoveryExecutionResponse(ContactDiscoveryRunResponse):
    """Queued Discovery Run with its durable WorkflowExecution identifier."""

    workflow_execution_id: UUID


class ContactDiscoveryRunSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    engagement_strategy_id: UUID
    status: ContactDiscoveryRunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    contact_count: int


class ContactDiscoveryRunCollectionResponse(BaseModel):
    items: list[ContactDiscoveryRunSummaryResponse]
    total: int
    limit: int
    offset: int


class ContactSourceResponse(BaseModel):
    """One public evidence locator and its supported contribution."""

    url: str
    description: str


class EngagementContactResponse(BaseModel):
    """Persisted contact fields exposed to Engagement API clients."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discovery_run_id: UUID
    full_name: str
    job_title: str | None
    company_name: str | None
    email: str | None
    linkedin_url: str | None
    source_urls: list[ContactSourceResponse]
    discovery_reason: str | None
    verification_status: VerificationStatus
    created_at: datetime
    updated_at: datetime


class OutreachDraftGenerationRequest(BaseModel):
    """Request to generate independent drafts for selected run contacts."""

    model_config = ConfigDict(extra="forbid")

    contact_ids: list[UUID] = Field(min_length=1, max_length=10)
    message_type: OutreachMessageType
    channel: OutreachChannel

    @model_validator(mode="after")
    def reject_duplicate_contacts(self) -> OutreachDraftGenerationRequest:
        if len(self.contact_ids) != len(set(self.contact_ids)):
            raise ValueError("contact_ids must not contain duplicates")
        return self


class OutreachDraftResponse(BaseModel):
    """Persisted outreach draft and owning contact/run identifiers."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contact_id: UUID
    contact_discovery_run_id: UUID
    message_type: OutreachMessageType
    channel: OutreachChannel
    subject: str | None
    body: str
    reason: str | None
    created_at: datetime
    updated_at: datetime


class OutreachDraftFailureResponse(BaseModel):
    """Safe per-contact failure returned for partial generation results."""

    contact_id: UUID
    error_category: str
    error: str


class OutreachDraftGenerationResponse(BaseModel):
    """Persisted successful drafts and safe failures from one generation batch."""

    contact_discovery_run_id: UUID
    requested_count: int
    successful_count: int
    failed_count: int
    drafts: list[OutreachDraftResponse]
    failures: list[OutreachDraftFailureResponse]


class OutreachDraftListResponse(BaseModel):
    """Paginated persisted drafts for a Contact Discovery Run."""

    items: list[OutreachDraftResponse]
    total: int
    limit: int
    offset: int


class OutreachDraftUpdateRequest(BaseModel):
    """Editable fields for a persisted outreach draft."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=4000)
    reason: str | None = Field(default=None, max_length=600)

    @model_validator(mode="after")
    def validate_patch_fields(self) -> OutreachDraftUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("at least one draft field must be provided")
        for field_name in {"subject", "body", "reason"} & self.model_fields_set:
            value = getattr(self, field_name)
            if isinstance(value, str):
                value = value.strip()
                if not value and field_name != "reason":
                    raise ValueError(f"{field_name} must not be empty")
                setattr(self, field_name, value or None)
        if "body" in self.model_fields_set and self.body is None:
            raise ValueError("body cannot be null")
        return self


class ExplorationRunStartRequest(BaseModel):
    """Research result set and companies selected to start an ExplorationRun."""

    model_config = ConfigDict(extra="forbid")

    research_run_id: UUID
    company_ids: list[UUID] = Field(min_length=1)


class ExplorationResponse(BaseModel):
    """Exploration data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    business_context: str
    max_obligations: int
    created_at: datetime
    updated_at: datetime


class ExplorationCollectionResponse(BaseModel):
    items: list[ExplorationResponse]
    total: int
    limit: int
    offset: int


class ExplorationObligationResponse(BaseModel):
    """Obligation data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_id: UUID
    description: str
    created_at: datetime


class ExplorationRunResponse(BaseModel):
    """Created ExplorationRun and its selected ResearchCompany references."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_id: UUID
    research_run_id: UUID
    status: ExplorationRunStatus
    started_at: datetime
    completed_at: datetime | None
    company_ids: list[UUID]


class ExplorationRunSummaryResponse(BaseModel):
    """Compact run provenance and selection summary for Exploration detail."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_id: UUID
    research_run_id: UUID
    status: ExplorationRunStatus
    created_at: datetime
    started_at: datetime
    completed_at: datetime | None
    campaign_name: str
    selected_company_count: int


class ExplorationRunCollectionResponse(BaseModel):
    items: list[ExplorationRunSummaryResponse]
    total: int
    limit: int
    offset: int


class ExplorationRunExecutionResponse(BaseModel):
    exploration_run_id: UUID
    status: ExplorationRunStatus


class ExplorationRunStatusResponse(BaseModel):
    id: UUID
    exploration_id: UUID
    status: ExplorationRunStatus
    research_run_id: UUID
    campaign_name: str
    selected_company_count: int
    created_at: datetime
    started_at: datetime
    completed_at: datetime | None


class ExplorationCompanyResultResponse(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    website: str | None
    domain: str | None


class ExplorationRunCompanyResponse(ExplorationCompanyResultResponse):
    model_config = ConfigDict(from_attributes=True)

    selectable_hypothesis_count: int


class ExplorationRunCompanyPageResponse(BaseModel):
    items: list[ExplorationRunCompanyResponse]
    total: int
    limit: int
    offset: int


class ExplorationEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_company_id: UUID
    exploration_obligation_id: UUID
    claim: str
    supporting_excerpt: str
    source_url: str
    requested_url: str | None
    source_title: str | None
    created_at: datetime


class ExplorationFactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_company_id: UUID
    statement: str
    created_at: datetime
    evidence_ids: list[UUID]


class ExplorationHypothesisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exploration_company_id: UUID
    statement: str
    created_at: datetime
    fact_ids: list[UUID]


class CampaignResponse(BaseModel):
    """Campaign data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    target_market: str | None
    industry: str | None
    keywords: list[str]
    company_size: CompanySizeCriteria | None
    target_count: int
    max_companies_to_research: int
    created_at: datetime
    updated_at: datetime
    sealed_at: datetime | None


class ResearchWorkflowResponse(BaseModel):
    """Concise result from a completed campaign research workflow."""

    research_run_id: UUID
    status: str
    companies_found: int


class ResearchRunExecutionResponse(BaseModel):
    """Accepted asynchronous Research execution."""

    research_run_id: UUID
    status: str


class CompanyResponse(BaseModel):
    """Company data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    website: str | None
    domain: str | None
    industry: str | None
    country: str | None
    state: str | None
    city: str | None
    employee_number: int | None
    created_at: datetime
    updated_at: datetime


class EvidenceResponse(BaseModel):
    """Evidence data returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    research_run_id: UUID | None
    criterion: str | None
    subject: str | None
    claim: str
    evidence_text: str
    source_url: str
    source_title: str | None
    source_type: str | None
    confidence: Decimal | None
    observed_at: datetime
    created_at: datetime


class CampaignCriteriaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target_market: str | None
    industry: str | None
    keywords: list[str]
    company_size: CompanySizeCriteria | None


class ResearchResultCampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    target_count: int
    max_companies_to_research: int
    criteria: CampaignCriteriaResponse


class ResearchRunResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    campaign_id: UUID
    status: str
    started_at: datetime
    completed_at: datetime | None
    error: str | None
    companies_found: int
    created_at: datetime


class QualificationCountsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    matched: int
    mismatched: int
    unknown: int


class ResearchSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    researched: int
    qualified: int
    not_qualified: int
    insufficient_evidence: int


class CriterionEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim: str
    evidence_text: str
    source_url: str
    source_title: str | None
    source_type: str | None


class QualificationModelAssessmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    state: Literal["supported", "unknown", "conflicting"]
    reason: str
    reason_truncated: bool = False


class QualificationValidationOverrideResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    original_state: Literal["supported", "unknown", "conflicting"]
    validated_state: Literal["supported", "unknown", "conflicting"]
    reason: str


class CriterionResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    criterion: str
    subject: str | None
    status: QualificationStatus
    reason: str
    evidence: list[CriterionEvidenceResponse]
    model_assessment: QualificationModelAssessmentResponse | None = None
    validation_override: QualificationValidationOverrideResponse | None = None


class CompanyResearchResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    company_id: UUID
    name: str
    website: str | None
    qualification_status: CompanyQualificationStatus
    summary: QualificationCountsResponse
    criteria: list[CriterionResultResponse]


class ResearchResultsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    research_run: ResearchRunResultResponse
    campaign: ResearchResultCampaignResponse
    summary: ResearchSummaryResponse
    companies: list[CompanyResearchResultResponse]


class ResearchRunListCampaignResponse(BaseModel):
    id: UUID
    name: str
    target_count: int
    max_companies_to_research: int


class ResearchRunListSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    researched: int
    qualified: int
    not_qualified: int
    insufficient_evidence: int


class ResearchRunListItemResponse(BaseModel):
    run_id: UUID
    status: str
    created_at: datetime
    started_at: datetime
    completed_at: datetime | None
    campaign: ResearchRunListCampaignResponse
    summary: ResearchRunListSummaryResponse
