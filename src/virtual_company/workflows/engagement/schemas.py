"""Pydantic structured-output contracts for Engagement LLM calls."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from virtual_company.domain.engagement.dtos import TargetRoleInput

MAX_CANDIDATES_PER_PAGE = 10


class ContactSearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=500)
    target_role_refs: list[str] = Field(min_length=1, strict=True)
    priority: int = Field(gt=0, strict=True)
    reason: str = Field(min_length=1, max_length=240)


class ContactQueryPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    queries: list[ContactSearchQuery] = Field(strict=True)


class ContactFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=255)
    job_title: str = Field(min_length=1, max_length=255)
    # Validate these per candidate so a missing value cannot invalidate the page.
    matched_target_role_ref: str | None = None
    reason: str | None = None
    excerpt: str = Field(min_length=1, max_length=1000)
    email: str | None = Field(default=None, max_length=320)
    linkedin_url: str | None = Field(default=None, max_length=400)


class ContactFindings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contacts: list[ContactFinding] = Field(max_length=MAX_CANDIDATES_PER_PAGE)


class RankedContactEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    contact_ref: str = Field(pattern=r"^c[1-9][0-9]*$")
    reason: str = Field(min_length=1, max_length=240)

    @field_validator("reason", mode="before")
    @classmethod
    def normalize_reason(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if not value.isprintable():
                raise ValueError("ranking reason must contain printable text")
        return value


class ContactRanking(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    ranked_contacts: list[RankedContactEntry] = Field(min_length=1)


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


class EngagementOutreachDraftOutput(BaseModel):
    """One bounded, structured customer-facing outreach draft."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(max_length=200)
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("subject", "body")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("text must not be empty")
        return value
