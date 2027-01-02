"""Tests for environment-backed application settings."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from virtual_company.config import Settings as _Settings


class Settings(_Settings):
    """Settings test wrapper that ignores the developer's dotenv file."""

    def __init__(self, **values: object) -> None:
        values.setdefault("_env_file", None)
        super().__init__(**values)


@pytest.fixture(autouse=True)
def isolate_settings_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)


def test_json_logging_is_default_for_machine_readable_research_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOG_FORMAT", raising=False)

    assert Settings().log_format == "json"


def test_openai_timeout_and_retry_defaults_and_environment_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "OPENAI_CONNECT_TIMEOUT_SECONDS",
        "OPENAI_READ_TIMEOUT_SECONDS",
        "OPENAI_MAX_RETRIES",
    ):
        monkeypatch.delenv(name, raising=False)

    defaults = Settings()
    assert defaults.openai_connect_timeout_seconds == 5
    assert defaults.openai_read_timeout_seconds == 120
    assert defaults.openai_max_retries == 1

    monkeypatch.setenv("OPENAI_CONNECT_TIMEOUT_SECONDS", "3.5")
    monkeypatch.setenv("OPENAI_READ_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("OPENAI_MAX_RETRIES", "0")
    configured = Settings()
    assert configured.openai_connect_timeout_seconds == 3.5
    assert configured.openai_read_timeout_seconds == 45
    assert configured.openai_max_retries == 0


def test_openai_output_and_reasoning_settings_have_role_aware_defaults_and_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "OPENAI_MAX_OUTPUT_TOKENS",
        "OPENAI_RESEARCH_MAX_OUTPUT_TOKENS",
        "OPENAI_REASONING_EFFORT",
        "OPENAI_RESEARCH_REASONING_EFFORT",
    ):
        monkeypatch.delenv(name, raising=False)

    defaults = Settings()
    assert defaults.openai_max_output_tokens == 32_768
    assert defaults.openai_research_max_output_tokens == 4_096
    assert defaults.openai_reasoning_effort is None
    assert defaults.openai_research_reasoning_effort is None

    monkeypatch.setenv("OPENAI_MAX_OUTPUT_TOKENS", "24576")
    monkeypatch.setenv("OPENAI_RESEARCH_MAX_OUTPUT_TOKENS", "2048")
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", "low")
    monkeypatch.setenv("OPENAI_RESEARCH_REASONING_EFFORT", "none")
    configured = Settings()
    assert configured.openai_max_output_tokens == 24_576
    assert configured.openai_research_max_output_tokens == 2_048
    assert configured.openai_reasoning_effort == "low"
    assert configured.openai_research_reasoning_effort == "none"

    assert Settings(openai_reasoning_effort="minimal").openai_reasoning_effort == (
        "minimal"
    )


def test_empty_openai_reasoning_settings_omit_reasoning_parameter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", "")
    monkeypatch.setenv("OPENAI_RESEARCH_REASONING_EFFORT", " ")

    settings = Settings()

    assert settings.openai_reasoning_effort is None
    assert settings.openai_research_reasoning_effort is None


def test_empty_research_output_limit_uses_global_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_MAX_OUTPUT_TOKENS", "12000")
    monkeypatch.setenv("OPENAI_RESEARCH_MAX_OUTPUT_TOKENS", "")

    settings = Settings()

    assert settings.openai_research_max_output_tokens is None
    assert settings.openai_max_output_tokens == 12_000


def test_qualification_fact_extraction_model_reads_environment_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_QUALIFICATION_FACT_EXTRACTION_MODEL", "gpt-6.1-terra")

    assert Settings().openai_qualification_fact_extraction_model == "gpt-6.1-terra"


def test_engagement_contact_discovery_settings_have_dedicated_defaults_and_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_names = (
        "LLM_ENGAGEMENT_CONTACT_DISCOVERY_PROVIDER",
        "OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_MODEL",
        "OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_REASONING_EFFORT",
        "ANTHROPIC_ENGAGEMENT_CONTACT_DISCOVERY_MODEL",
    )
    for name in env_names:
        monkeypatch.delenv(name, raising=False)

    defaults = Settings()
    assert defaults.llm_engagement_contact_discovery_provider is None
    assert defaults.openai_engagement_contact_discovery_model == "gpt-6-luna"
    assert defaults.openai_engagement_contact_discovery_reasoning_effort == "medium"
    assert defaults.anthropic_engagement_contact_discovery_model == "claude-sonnet-5"

    monkeypatch.setenv("LLM_ENGAGEMENT_CONTACT_DISCOVERY_PROVIDER", "anthropic")
    monkeypatch.setenv(
        "OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_MODEL", "contact-openai-model"
    )
    monkeypatch.setenv(
        "OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_REASONING_EFFORT", "high"
    )
    monkeypatch.setenv(
        "ANTHROPIC_ENGAGEMENT_CONTACT_DISCOVERY_MODEL", "contact-anthropic-model"
    )
    configured = Settings()
    assert configured.llm_engagement_contact_discovery_provider == "anthropic"
    assert configured.openai_engagement_contact_discovery_model == (
        "contact-openai-model"
    )
    assert configured.openai_engagement_contact_discovery_reasoning_effort == "high"
    assert configured.anthropic_engagement_contact_discovery_model == (
        "contact-anthropic-model"
    )


def test_engagement_strategy_generation_reasoning_effort_defaults_and_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(
        "OPENAI_ENGAGEMENT_STRATEGY_GENERATION_REASONING_EFFORT", raising=False
    )
    assert Settings().openai_engagement_strategy_generation_reasoning_effort == "medium"

    monkeypatch.setenv(
        "OPENAI_ENGAGEMENT_STRATEGY_GENERATION_REASONING_EFFORT", "high"
    )
    assert Settings().openai_engagement_strategy_generation_reasoning_effort == "high"


def test_contact_discovery_query_and_budget_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    variables = {
        "LLM_CONTACT_DISCOVERY_QUERY_GENERATION_PROVIDER": "anthropic",
        "OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_MODEL": "custom-openai",
        "OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_REASONING_EFFORT": "low",
        "ANTHROPIC_CONTACT_DISCOVERY_QUERY_GENERATION_MODEL": "custom-anthropic",
        "CONTACT_DISCOVERY_MAX_QUERIES": "2",
        "CONTACT_DISCOVERY_RESULTS_PER_QUERY": "3",
        "CONTACT_DISCOVERY_MAX_CANDIDATES": "4",
        "CONTACT_DISCOVERY_MAX_CONTACTS": "1",
    }
    for name in variables:
        monkeypatch.delenv(name, raising=False)
    defaults = Settings()
    assert defaults.openai_contact_discovery_query_generation_model == "gpt-6-luna"
    assert defaults.openai_contact_discovery_query_generation_reasoning_effort == "medium"
    budget_fields = tuple(name.lower() for name in tuple(variables)[4:])
    assert tuple(getattr(defaults, name) for name in budget_fields) == (5, 10, 20, 10)

    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    configured = Settings()
    assert configured.llm_contact_discovery_query_generation_provider == "anthropic"
    assert configured.openai_contact_discovery_query_generation_model == "custom-openai"
    assert configured.openai_contact_discovery_query_generation_reasoning_effort == "low"
    assert configured.anthropic_contact_discovery_query_generation_model == "custom-anthropic"
    assert tuple(getattr(configured, name) for name in budget_fields) == (2, 3, 4, 1)


def test_outreach_generation_settings_have_bounded_defaults_and_overrides() -> None:
    defaults = Settings()
    assert defaults.llm_engagement_outreach_generation_provider is None
    assert defaults.openai_engagement_outreach_generation_model == "gpt-6.1-terra"
    assert defaults.anthropic_engagement_outreach_generation_model == "claude-sonnet-5"
    assert defaults.engagement_outreach_generation_max_contacts == 10
    assert defaults.engagement_outreach_generation_concurrency == 3
    assert defaults.engagement_outreach_generation_timeout_seconds == 60

    configured = Settings(
        engagement_outreach_generation_max_contacts=5,
        engagement_outreach_generation_concurrency=2,
        engagement_outreach_generation_timeout_seconds=90,
    )
    assert configured.engagement_outreach_generation_max_contacts == 5
    assert configured.engagement_outreach_generation_concurrency == 2
    assert configured.engagement_outreach_generation_timeout_seconds == 90


def test_outreach_generation_llm_settings_read_dedicated_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "LLM_ENGAGEMENT_OUTREACH_GENERATION_PROVIDER",
        "OPENAI_ENGAGEMENT_OUTREACH_GENERATION_MODEL",
        "ANTHROPIC_ENGAGEMENT_OUTREACH_GENERATION_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_ENGAGEMENT_OUTREACH_GENERATION_PROVIDER", "anthropic")
    monkeypatch.setenv("OPENAI_ENGAGEMENT_OUTREACH_GENERATION_MODEL", "terra-custom")
    monkeypatch.setenv(
        "ANTHROPIC_ENGAGEMENT_OUTREACH_GENERATION_MODEL", "anthropic-custom"
    )

    settings = Settings()
    assert settings.llm_engagement_outreach_generation_provider == "anthropic"
    assert settings.openai_engagement_outreach_generation_model == "terra-custom"
    assert settings.anthropic_engagement_outreach_generation_model == "anthropic-custom"


def test_empty_qualification_fact_model_environment_value_is_preserved_for_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_QUALIFICATION_FACT_EXTRACTION_MODEL", "")

    assert Settings().openai_qualification_fact_extraction_model == ""


def test_env_example_has_no_duplicate_configuration_keys() -> None:
    from collections import Counter

    keys = [
        line.split("=", maxsplit=1)[0].strip()
        for line in Path(".env.example").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    ]

    assert [key for key, count in Counter(keys).items() if count > 1] == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("openai_max_output_tokens", 0),
        ("openai_max_output_tokens", -1),
        ("openai_max_output_tokens", True),
        ("openai_max_output_tokens", 2.5),
        ("openai_research_max_output_tokens", 0),
        ("openai_research_max_output_tokens", -1),
        ("openai_research_max_output_tokens", False),
        ("openai_research_max_output_tokens", 2.5),
        ("openai_reasoning_effort", "invalid"),
        ("openai_research_reasoning_effort", "invalid"),
    ],
)
def test_invalid_openai_output_and_reasoning_settings_are_rejected(
    field: str, value: object
) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("openai_connect_timeout_seconds", 0),
        ("openai_connect_timeout_seconds", -1),
        ("openai_read_timeout_seconds", 0),
        ("openai_read_timeout_seconds", -1),
        ("openai_max_retries", -1),
        ("openai_max_retries", True),
        ("openai_max_retries", 1.5),
        ("openai_max_retries", "bad"),
    ],
)
def test_invalid_openai_timeout_and_retry_settings_are_rejected(
    field: str, value: object
) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_research_limit_is_not_an_environment_setting() -> None:
    assert "research_max_candidate_pool_size" not in Settings.model_fields


def test_fetch_success_targets_are_configurable_and_keep_existing_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("COMPANY_RESEARCH_MAX_FETCHES_PER_COMPANY", raising=False)
    monkeypatch.delenv(
        "COMPANY_RESEARCH_FOLLOWUP_MAX_FETCHES_PER_COMPANY", raising=False
    )
    defaults = Settings()
    assert defaults.company_research_successful_fetch_target_per_company == 5
    assert defaults.company_research_followup_successful_fetch_target_per_company == 3

    monkeypatch.setenv("COMPANY_RESEARCH_SUCCESSFUL_FETCH_TARGET_PER_COMPANY", "7")
    monkeypatch.setenv(
        "COMPANY_RESEARCH_FOLLOWUP_SUCCESSFUL_FETCH_TARGET_PER_COMPANY", "4"
    )
    configured = Settings()
    assert configured.company_research_successful_fetch_target_per_company == 7
    assert configured.company_research_followup_successful_fetch_target_per_company == 4


def test_exploration_fact_extraction_limits_have_independent_defaults() -> None:
    settings = Settings()

    assert settings.exploration_fact_extraction_concurrency == 3
    assert settings.exploration_fact_extraction_timeout_seconds == 60
    assert settings.exploration_fact_extraction_max_evidence_per_chunk == 20
    assert settings.exploration_fact_extraction_max_chars_per_chunk == 30_000


def test_exploration_source_ranking_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXPLORATION_MAX_SELECTED_SOURCES_PER_OBLIGATION", raising=False)
    monkeypatch.delenv("EXPLORATION_SOURCE_RANKING_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("OPENAI_EXPLORATION_SOURCE_RANKING_REASONING_EFFORT", raising=False)
    defaults = Settings()
    assert defaults.exploration_max_selected_sources_per_obligation == 15
    assert defaults.exploration_source_ranking_timeout_seconds == 60
    assert defaults.openai_exploration_source_ranking_reasoning_effort == "medium"
    monkeypatch.setenv("EXPLORATION_MAX_SELECTED_SOURCES_PER_OBLIGATION", "7")
    monkeypatch.setenv("EXPLORATION_SOURCE_RANKING_TIMEOUT_SECONDS", "12")
    monkeypatch.setenv("OPENAI_EXPLORATION_SOURCE_RANKING_REASONING_EFFORT", "high")
    configured = Settings()
    assert configured.exploration_max_selected_sources_per_obligation == 7
    assert configured.exploration_source_ranking_timeout_seconds == 12
    assert configured.openai_exploration_source_ranking_reasoning_effort == "high"


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "bad"])
def test_invalid_exploration_source_limit(value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(exploration_max_selected_sources_per_obligation=value)


def test_contact_source_ranking_budget_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    timeout_key = "CONTACT_DISCOVERY_SOURCE_RANKING_TIMEOUT_SECONDS"
    token_key = "OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_MAX_OUTPUT_TOKENS"
    monkeypatch.delenv(timeout_key, raising=False)
    monkeypatch.delenv(token_key, raising=False)
    defaults = Settings()
    assert defaults.contact_discovery_source_ranking_timeout_seconds == 30
    assert defaults.openai_contact_discovery_source_ranking_max_output_tokens == 4096

    monkeypatch.setenv(timeout_key, "12.5")
    monkeypatch.setenv(token_key, "2048")
    configured = Settings()
    assert configured.contact_discovery_source_ranking_timeout_seconds == 12.5
    assert configured.openai_contact_discovery_source_ranking_max_output_tokens == 2048


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contact_discovery_source_ranking_timeout_seconds", 0),
        ("contact_discovery_source_ranking_timeout_seconds", 301),
        ("openai_contact_discovery_source_ranking_max_output_tokens", 0),
        ("openai_contact_discovery_source_ranking_max_output_tokens", True),
        ("openai_contact_discovery_source_ranking_max_output_tokens", 1.5),
    ],
)
def test_invalid_contact_source_ranking_budgets(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_taskiq_settings_have_safe_defaults_and_environment_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TASKIQ_REDIS_URL", raising=False)
    monkeypatch.delenv("TASKIQ_IDLE_TIMEOUT_MS", raising=False)
    monkeypatch.delenv("TASKIQ_WORKER_CONCURRENCY", raising=False)
    monkeypatch.delenv("TASKIQ_RUNNING_STALE_AFTER_SECONDS", raising=False)

    defaults = Settings()
    assert defaults.taskiq_redis_url == "redis://localhost:6379/0"
    assert defaults.taskiq_stream_name == "virtual-company-tasks"
    assert defaults.taskiq_consumer_group == "virtual-company-workers"
    assert defaults.taskiq_idle_timeout_ms == 86_400_000
    assert defaults.taskiq_reclaim_lock_timeout_seconds == 30
    assert defaults.taskiq_worker_concurrency == 1
    assert defaults.taskiq_worker_shutdown_grace_seconds == 3600
    assert defaults.taskiq_heartbeat_interval_seconds == 30
    assert defaults.taskiq_running_stale_after_seconds == 300
    assert defaults.taskiq_queued_stale_after_seconds == 86400
    assert defaults.taskiq_reconciliation_interval_seconds == 30
    assert defaults.taskiq_reconciliation_enabled is True

    monkeypatch.setenv("TASKIQ_REDIS_URL", "redis://example:6379/2")
    monkeypatch.setenv("TASKIQ_IDLE_TIMEOUT_MS", "120000")
    monkeypatch.setenv("TASKIQ_WORKER_CONCURRENCY", "3")
    monkeypatch.setenv("TASKIQ_RUNNING_STALE_AFTER_SECONDS", "480")
    configured = Settings()
    assert configured.taskiq_redis_url == "redis://example:6379/2"
    assert configured.taskiq_idle_timeout_ms == 120_000
    assert configured.taskiq_worker_concurrency == 3
    assert configured.taskiq_running_stale_after_seconds == 480


@pytest.mark.parametrize(
    "settings",
    [
        {"taskiq_heartbeat_interval_seconds": 1201},
        {"taskiq_queued_stale_after_seconds": 20},
    ],
)
def test_inconsistent_taskiq_lifecycle_settings_are_rejected(settings) -> None:
    with pytest.raises(ValidationError):
        Settings(**settings)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("taskiq_idle_timeout_ms", 0),
        ("taskiq_reclaim_lock_timeout_seconds", 0),
        ("taskiq_worker_concurrency", 0),
        ("taskiq_worker_concurrency", 101),
        ("taskiq_worker_shutdown_grace_seconds", 0),
    ],
)
def test_invalid_taskiq_settings_are_rejected(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_exploration_hypothesis_maximum_default_and_environment_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("EXPLORATION_HYPOTHESIS_MAX_HYPOTHESES", raising=False)
    assert Settings().exploration_hypothesis_max_hypotheses == 10

    monkeypatch.setenv("EXPLORATION_HYPOTHESIS_MAX_HYPOTHESES", "15")
    assert Settings().exploration_hypothesis_max_hypotheses == 15


@pytest.mark.parametrize("value", [0, 21, -1, True, 1.5, "bad"])
def test_invalid_exploration_hypothesis_maximum_fails_settings_validation(value) -> None:
    with pytest.raises(ValidationError):
        Settings(exploration_hypothesis_max_hypotheses=value)


def test_engagement_strategy_default_and_env_example(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ENGAGEMENT_MAX_STRATEGIES", raising=False)
    assert Settings().engagement_max_strategies == 5
    example = Path(__file__).resolve().parents[1] / ".env.example"
    assert "ENGAGEMENT_MAX_STRATEGIES=5" in example.read_text().splitlines()


@pytest.mark.parametrize("value", ["1", "7", "10"])
def test_engagement_strategy_default_loads_from_environment(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ENGAGEMENT_MAX_STRATEGIES", value)
    assert Settings().engagement_max_strategies == int(value)


@pytest.mark.parametrize("value", ["0", "-1", "11", "true", "7.0", "bad"])
def test_engagement_strategy_default_rejects_invalid_environment(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ENGAGEMENT_MAX_STRATEGIES", value)
    with pytest.raises(ValidationError, match="engagement_max_strategies"):
        Settings()
