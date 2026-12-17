"""Typed business-operation inputs for Engagement services."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from virtual_company.domain.engagement.contracts import (
    DEFAULT_ENGAGEMENT_STRATEGIES,
    MAX_ENGAGEMENT_STRATEGIES,
    MIN_ENGAGEMENT_STRATEGIES,
    ContactDiscoveryRunStatus,
    OutreachChannel,
    OutreachMessageType,
    VerificationStatus,
)


class _EngagementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EngagementCreate(_EngagementInput):
    name: str = Field(max_length=255)
    description: str | None = None
    exploration_id: UUID


class EngagementUpdate(_EngagementInput):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = None
    exploration_id: UUID | None = None

    @model_validator(mode="after")
    def reject_null_nonnullable_fields(self) -> EngagementUpdate:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        if "exploration_id" in self.model_fields_set and self.exploration_id is None:
            raise ValueError("exploration_id cannot be null")
        return self


class EngagementRunTargetCreate(_EngagementInput):
    exploration_company_id: UUID
    hypothesis_ids: list[UUID] = Field(min_length=1)

    @field_validator("hypothesis_ids")
    @classmethod
    def reject_duplicate_hypotheses(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("hypothesis_ids must not contain duplicates")
        return value


class EngagementRunCreate(_EngagementInput):
    engagement_id: UUID
    targets: list[EngagementRunTargetCreate] = Field(min_length=1, max_length=1)
    max_strategies: int = Field(
        default=DEFAULT_ENGAGEMENT_STRATEGIES,
        strict=True,
        ge=MIN_ENGAGEMENT_STRATEGIES,
        le=MAX_ENGAGEMENT_STRATEGIES,
    )


@dataclass(frozen=True)
class EngagementCampaignProjection:
    id: UUID
    name: str
    description: str | None
    exploration_id: UUID
    exploration_name: str
    run_count: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class EngagementRunTargetSummaryProjection:
    id: UUID
    exploration_company_id: UUID
    company_id: UUID
    company_name: str


@dataclass(frozen=True)
class EngagementRunSelectedHypothesisProjection:
    id: UUID
    statement: str


@dataclass(frozen=True)
class EngagementRunSummaryProjection:
    id: UUID
    engagement_id: UUID
    max_strategies: int
    status: str
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    engagement_name: str
    exploration_id: UUID
    exploration_name: str
    source_exploration_run_id: UUID
    source_exploration_run_status: str
    source_exploration_run_started_at: datetime
    source_exploration_run_completed_at: datetime | None
    target_companies: list[EngagementRunTargetSummaryProjection]
    selected_hypothesis_count: int
    generated_strategy_count: int


@dataclass(frozen=True)
class EngagementRunDetailTargetProjection(EngagementRunTargetSummaryProjection):
    hypotheses: list[EngagementRunSelectedHypothesisProjection]


@dataclass(frozen=True)
class EngagementRunDetailProjection:
    id: UUID
    engagement_id: UUID
    max_strategies: int
    status: str
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    engagement_name: str
    exploration_id: UUID
    exploration_name: str
    source_exploration_run_id: UUID
    source_exploration_run_status: str
    source_exploration_run_started_at: datetime
    source_exploration_run_completed_at: datetime | None
    selected_hypothesis_count: int
    generated_strategy_count: int
    targets: list[EngagementRunDetailTargetProjection]


@dataclass(frozen=True)
class EngagementRunProjectionPage:
    items: list[EngagementRunSummaryProjection]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class ContactDiscoveryRunSummary:
    id: UUID
    engagement_strategy_id: UUID
    status: ContactDiscoveryRunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    contact_count: int


@dataclass(frozen=True)
class ContactDiscoveryRunDetail:
    id: UUID
    engagement_strategy_id: UUID
    status: ContactDiscoveryRunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    workflow_execution_id: UUID | None


@dataclass(frozen=True)
class ContactDiscoveryExecutionResult:
    id: UUID
    engagement_strategy_id: UUID
    status: ContactDiscoveryRunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    workflow_execution_id: UUID


@dataclass(frozen=True)
class ContactDiscoveryRunPage:
    items: list[ContactDiscoveryRunSummary]
    total: int
    limit: int
    offset: int


class TargetRoleInput(_EngagementInput):
    role: str = Field(min_length=1)
    priority: int = Field(gt=0, strict=True)
    reason: str = Field(min_length=1)

    @field_validator("role", "reason")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty")
        return value


class StrategyInput(_EngagementInput):
    name: str = Field(max_length=255)
    value_proposition: str
    outreach_angle: str
    target_roles: list[TargetRoleInput] = Field(default_factory=list)
    reasoning: str | None = None
    hypothesis_ids: list[UUID] = Field(default_factory=list)

    @field_validator("name", "value_proposition", "outreach_angle")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty")
        return value

    @field_validator("reasoning")
    @classmethod
    def normalize_reasoning(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("hypothesis_ids")
    @classmethod
    def reject_duplicate_hypotheses(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("hypothesis_ids must not contain duplicates")
        return value

    @model_validator(mode="after")
    def require_unique_role_priorities(self) -> StrategyInput:
        priorities = [role.priority for role in self.target_roles]
        if len(priorities) != len(set(priorities)):
            raise ValueError("target role priorities must be unique")
        return self


class ContactDiscoveryRunCreate(_EngagementInput):
    engagement_strategy_id: UUID


class ContactSourceInput(_EngagementInput):
    url: str = Field(min_length=1)
    description: str = Field(min_length=1)

    @field_validator("url", "description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty")
        return value


class ContactCreate(_EngagementInput):
    full_name: str = Field(max_length=255)
    job_title: str | None = Field(default=None, max_length=255)
    company_name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    linkedin_url: str | None = None
    source_urls: list[ContactSourceInput] = Field(default_factory=list)
    discovery_reason: str | None = None
    verification_status: VerificationStatus


class OutreachDraftCreate(_EngagementInput):
    message_type: OutreachMessageType
    channel: OutreachChannel
    subject: str | None = None
    body: str
    reason: str | None = None


class OutreachGenerationRequest(_EngagementInput):
    contact_discovery_run_id: UUID
    contact_ids: list[UUID] = Field(min_length=1, max_length=10)
    message_type: OutreachMessageType
    channel: OutreachChannel

    @field_validator("contact_ids")
    @classmethod
    def reject_duplicate_contacts(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("contact_ids must not contain duplicates")
        return value


class OutreachGenerationContactResult(_EngagementInput):
    contact_id: UUID
    draft_id: UUID | None = None
    error_category: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def require_success_or_failure(self) -> OutreachGenerationContactResult:
        succeeded = self.draft_id is not None
        failed = self.error_category is not None and self.error_message is not None
        if succeeded and (
            self.error_category is not None or self.error_message is not None
        ):
            raise ValueError("successful result cannot contain failure details")
        if not succeeded and not failed:
            raise ValueError("result must contain either a draft or a failure")
        return self


class OutreachDraftProjection(_EngagementInput):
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


class OutreachDraftFailure(_EngagementInput):
    contact_id: UUID
    error_category: str
    error: str


class OutreachGenerationBatchResult(_EngagementInput):
    contact_discovery_run_id: UUID
    requested_count: int
    successful_count: int
    failed_count: int
    results: list[OutreachGenerationContactResult]
    drafts: list[OutreachDraftProjection] = Field(default_factory=list)
    failures: list[OutreachDraftFailure] = Field(default_factory=list)


class OutreachDraftUpdate(_EngagementInput):
    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=4000)
    reason: str | None = Field(default=None, max_length=600)

    @model_validator(mode="after")
    def require_body_and_prevent_null_body(self) -> OutreachDraftUpdate:
        if not self.model_fields_set:
            raise ValueError("at least one draft field must be provided")
        if "body" in self.model_fields_set and self.body is None:
            raise ValueError("body cannot be null")
        return self
