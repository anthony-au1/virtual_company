"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from virtual_company.domain.engagement.contracts import (
    DEFAULT_ENGAGEMENT_STRATEGIES,
    MAX_ENGAGEMENT_STRATEGIES,
    MIN_ENGAGEMENT_STRATEGIES,
)

DEFAULT_DATABASE_URL = "postgresql+asyncpg://virtual_company:virtual_company@localhost:5432/virtual_company"
DEFAULT_EXPLORATION_SOURCE_LIMIT = 15
OpenAIReasoningEffort = Literal[
    "none", "minimal", "low", "medium", "high", "xhigh", "max"
]


class Settings(BaseSettings):
    """Runtime settings for infrastructure integrations."""

    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = DEFAULT_DATABASE_URL
    taskiq_redis_url: str = "redis://localhost:6379/0"
    taskiq_stream_name: str = "virtual-company-tasks"
    taskiq_consumer_group: str = "virtual-company-workers"
    taskiq_idle_timeout_ms: int = Field(default=86_400_000, ge=1)
    taskiq_reclaim_lock_timeout_seconds: float = Field(default=30, gt=0)
    taskiq_worker_concurrency: int = Field(default=1, ge=1, le=100)
    taskiq_worker_shutdown_grace_seconds: int = Field(default=3600, ge=1)
    taskiq_heartbeat_interval_seconds: int = Field(default=30, ge=1)
    taskiq_running_stale_after_seconds: int = Field(default=300, ge=1)
    taskiq_queued_stale_after_seconds: int = Field(default=86_400, ge=1)
    taskiq_reconciliation_interval_seconds: int = Field(default=30, ge=1)
    taskiq_reconciliation_enabled: bool = True
    environment: str = "local"
    log_level: str = "INFO"
    log_format: str = "json"
    otel_enabled: bool = True
    otel_service_name: str = "virtual-company"
    langfuse_enabled: bool = False
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_capture_io: bool = False
    llm_provider: str = "openai"
    llm_research_provider: str | None = None
    llm_research_source_ranking_provider: str | None = None
    llm_extraction_provider: str | None = None
    llm_obligation_generation_provider: str | None = None
    llm_exploration_query_generation_provider: str | None = None
    llm_exploration_source_ranking_provider: str | None = None
    llm_exploration_evidence_extraction_provider: str | None = None
    llm_exploration_fact_extraction_provider: str | None = None
    llm_exploration_hypothesis_generation_provider: str | None = None
    llm_engagement_strategy_generation_provider: str | None = None
    llm_contact_discovery_query_generation_provider: str | None = None
    llm_contact_discovery_source_ranking_provider: str | None = None
    llm_contact_discovery_ranking_provider: str | None = None
    llm_engagement_contact_discovery_provider: str | None = None
    llm_engagement_outreach_generation_provider: str | None = None
    openai_api_key: SecretStr | None = None
    openai_connect_timeout_seconds: float = Field(default=5, gt=0)
    openai_read_timeout_seconds: float = Field(default=120, gt=0)
    openai_max_retries: int = Field(default=1, ge=0)
    openai_max_output_tokens: int = Field(default=32_768, ge=1)
    openai_research_max_output_tokens: int | None = Field(default=4_096, ge=1)
    openai_reasoning_effort: OpenAIReasoningEffort | None = None
    openai_research_reasoning_effort: OpenAIReasoningEffort | None = None
    openai_research_source_ranking_reasoning_effort: OpenAIReasoningEffort = "low"
    openai_engagement_strategy_generation_reasoning_effort: OpenAIReasoningEffort = (
        "medium"
    )
    openai_research_model: str = "gpt-6.1-terra"
    openai_research_source_ranking_model: str = "gpt-6-luna"
    openai_extraction_model: str = "gpt-6-luna"
    openai_qualification_fact_extraction_model: str = "gpt-6.1-terra"
    openai_obligation_generation_model: str = "gpt-6.1-terra"
    openai_exploration_query_generation_model: str = "gpt-6.1-terra"
    openai_exploration_source_ranking_model: str = "gpt-6.1-terra"
    openai_exploration_source_ranking_reasoning_effort: OpenAIReasoningEffort = "medium"
    openai_exploration_evidence_extraction_model: str = "gpt-6-luna"
    openai_exploration_fact_extraction_model: str = "gpt-6.1-terra"
    openai_exploration_hypothesis_generation_model: str = "gpt-6.1-terra"
    openai_engagement_strategy_generation_model: str = "gpt-6.1-terra"
    openai_contact_discovery_query_generation_model: str = "gpt-6-luna"
    openai_contact_discovery_query_generation_reasoning_effort: OpenAIReasoningEffort = (
        "medium"
    )
    openai_contact_discovery_source_ranking_model: str = "gpt-6-luna"
    openai_contact_discovery_source_ranking_reasoning_effort: OpenAIReasoningEffort = (
        "medium"
    )
    openai_contact_discovery_source_ranking_max_output_tokens: int = Field(
        default=4_096, ge=1
    )
    openai_engagement_contact_discovery_model: str = "gpt-6-luna"
    openai_contact_discovery_ranking_model: str = "gpt-6-luna"
    openai_contact_discovery_ranking_reasoning_effort: OpenAIReasoningEffort = "low"
    openai_engagement_contact_discovery_reasoning_effort: OpenAIReasoningEffort = "medium"
    openai_engagement_outreach_generation_model: str = "gpt-6.1-terra"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5"
    anthropic_research_source_ranking_model: str = "claude-sonnet-5"
    anthropic_obligation_generation_model: str = "claude-sonnet-5"
    anthropic_exploration_query_generation_model: str = "claude-sonnet-5"
    anthropic_exploration_source_ranking_model: str = "claude-sonnet-5"
    anthropic_exploration_evidence_extraction_model: str = "claude-sonnet-5"
    anthropic_exploration_fact_extraction_model: str = "claude-sonnet-5"
    anthropic_exploration_hypothesis_generation_model: str = "claude-sonnet-5"
    anthropic_engagement_strategy_generation_model: str = "claude-sonnet-5"
    anthropic_contact_discovery_query_generation_model: str = "claude-sonnet-5"
    anthropic_contact_discovery_source_ranking_model: str = "claude-sonnet-5"
    anthropic_contact_discovery_ranking_model: str = "claude-sonnet-5"
    anthropic_engagement_contact_discovery_model: str = "claude-sonnet-5"
    anthropic_engagement_outreach_generation_model: str = "claude-sonnet-5"
    web_search_provider: Literal["tavily", "exa"] = "tavily"
    web_search_max_results: int = Field(default=10, ge=1, le=10)
    web_search_max_total_results: int = Field(default=30, ge=1)
    web_search_concurrency: int = Field(default=3, ge=1, le=10)
    company_research_query_count: int = Field(default=5, ge=1, le=6)
    company_research_max_results_per_query: int = Field(default=5, ge=1, le=10)
    company_research_max_results_per_company: int = Field(default=15, ge=1)
    company_research_successful_fetch_target_per_company: int = Field(
        default=5, ge=1, le=20
    )
    company_research_max_investigation_rounds: int = Field(default=2, ge=0, le=10)
    company_research_followup_search_queries_per_company: int = Field(
        default=3, ge=1, le=6
    )
    company_research_followup_successful_fetch_target_per_company: int = Field(
        default=3, ge=1, le=20
    )
    web_fetch_timeout_seconds: float = Field(default=15, gt=0, le=60)
    web_fetch_max_response_bytes: int = Field(default=2_000_000, ge=1, le=10_000_000)
    web_fetch_max_content_chars: int = Field(default=50_000, ge=1, le=200_000)
    web_fetch_concurrency: int = Field(default=5, ge=1, le=20)
    evidence_extraction_concurrency: int = Field(default=3, ge=1, le=10)
    evidence_max_excerpt_chars: int = Field(default=1_000, ge=1, le=10_000)
    exploration_evidence_extraction_concurrency: int = Field(default=3, ge=1, le=10)
    exploration_max_selected_sources_per_obligation: int = Field(
        default=DEFAULT_EXPLORATION_SOURCE_LIMIT, ge=1
    )
    exploration_source_ranking_timeout_seconds: float = Field(default=60, gt=0, le=300)
    exploration_evidence_max_excerpt_chars: int = Field(default=1_000, ge=1, le=10_000)
    exploration_fact_extraction_concurrency: int = Field(default=3, ge=1, le=10)
    exploration_fact_extraction_timeout_seconds: float = Field(default=60, gt=0, le=300)
    exploration_fact_extraction_max_evidence_per_chunk: int = Field(
        default=20, ge=1, le=100
    )
    exploration_fact_extraction_max_chars_per_chunk: int = Field(
        default=30_000, ge=1, le=200_000
    )
    exploration_hypothesis_generation_timeout_seconds: float = Field(
        default=60, gt=0, le=300
    )
    exploration_hypothesis_generation_max_input_chars: int = Field(
        default=100_000, ge=1, le=1_000_000
    )
    exploration_hypothesis_max_hypotheses: int = Field(
        default=10, ge=1, le=20
    )
    engagement_max_strategies: int = Field(
        default=DEFAULT_ENGAGEMENT_STRATEGIES,
        strict=True,
        ge=MIN_ENGAGEMENT_STRATEGIES,
        le=MAX_ENGAGEMENT_STRATEGIES,
    )
    contact_discovery_max_queries: int = Field(default=5, ge=1, le=6)
    contact_discovery_results_per_query: int = Field(default=10, ge=1, le=10)
    contact_discovery_max_candidates: int = Field(default=20, ge=1, le=60)
    contact_discovery_source_ranking_timeout_seconds: float = Field(
        default=30, gt=0, le=300
    )
    contact_discovery_max_contacts: int = Field(default=10, ge=1, le=30)
    engagement_outreach_generation_max_contacts: int = Field(default=10, ge=1, le=10)
    engagement_outreach_generation_concurrency: int = Field(default=3, ge=1, le=10)
    engagement_outreach_generation_timeout_seconds: float = Field(
        default=60, gt=0, le=300
    )
    tavily_api_key: SecretStr | None = None
    tavily_search_depth: Literal["basic", "advanced"] = "basic"
    exa_api_key: SecretStr | None = None

    @field_validator("engagement_max_strategies", mode="before")
    @classmethod
    def parse_engagement_max_strategies(cls, value: object) -> object:
        return int(value) if isinstance(value, str) else value

    @field_validator("exploration_hypothesis_max_hypotheses", mode="before")
    @classmethod
    def reject_non_integer_hypothesis_maximum(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError(  # noqa: TRY004 - Pydantic uses ValueError for validation
                "exploration_hypothesis_max_hypotheses must be an integer"
            )
        return value

    @field_validator("openai_max_retries", mode="before")
    @classmethod
    def reject_non_integer_openai_max_retries(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError(  # noqa: TRY004 - Pydantic reports validator errors
                "openai_max_retries must be an integer"
            )
        return value

    @field_validator("exploration_max_selected_sources_per_obligation", mode="before")
    @classmethod
    def reject_non_integer_exploration_source_limit(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Exploration source limit must be a positive integer")
        return value

    @field_validator(
        "openai_max_output_tokens",
        "openai_research_max_output_tokens",
        "openai_contact_discovery_source_ranking_max_output_tokens",
        mode="before",
    )
    @classmethod
    def reject_non_integer_openai_output_limits(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError(  # noqa: TRY004 - Pydantic wraps validator errors
                "OpenAI output-token limits must be positive integers"
            )
        return value

    @field_validator("openai_research_max_output_tokens", mode="before")
    @classmethod
    def normalize_empty_openai_research_output_limit(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "openai_reasoning_effort", "openai_research_reasoning_effort", mode="before"
    )
    @classmethod
    def normalize_empty_openai_reasoning_effort(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_taskiq_lifecycle_intervals(self) -> Settings:
        if self.taskiq_running_stale_after_seconds < (
            self.taskiq_heartbeat_interval_seconds * 3
        ):
            raise ValueError(
                "taskiq_running_stale_after_seconds must be at least three "
                "heartbeat intervals"
            )
        if self.taskiq_queued_stale_after_seconds <= (
            self.taskiq_reconciliation_interval_seconds
        ):
            raise ValueError(
                "taskiq_queued_stale_after_seconds must exceed the "
                "reconciliation interval"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide application settings."""
    return Settings()
