"""Pydantic structured-output contracts for Engagement LLM calls."""

from pydantic import BaseModel, ConfigDict, Field

from virtual_company.domain.engagement.dtos import TargetRoleInput

MAX_CANDIDATES_PER_PAGE = 10


class ContactFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=255)
    job_title: str = Field(min_length=1, max_length=255)
    excerpt: str = Field(min_length=1, max_length=1000)
    email: str | None = Field(default=None, max_length=320)
    linkedin_url: str | None = Field(default=None, max_length=400)


class ContactFindings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contacts: list[ContactFinding] = Field(max_length=MAX_CANDIDATES_PER_PAGE)


class GeneratedEngagementStrategy(BaseModel):
    """One unpersisted Strategy returned by structured generation."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value_proposition: str
    outreach_angle: str
    target_roles: list[TargetRoleInput] = Field(default_factory=list, strict=True)
    reasoning: str | None = None
    hypothesis_refs: list[str] = Field(strict=True, min_length=1)


class EngagementStrategyGenerationOutput(BaseModel):
    """Structured Strategy collection; fewer than the maximum is valid."""

    model_config = ConfigDict(extra="forbid")

    strategies: list[GeneratedEngagementStrategy] = Field(strict=True)
