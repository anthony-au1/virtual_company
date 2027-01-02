"""Tests for configuration-based LLM role resolution."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from virtual_company.config import Settings as _Settings
from virtual_company.llm import (
    AnthropicProvider,
    LLMConfigurationError,
    LLMRegistry,
    LLMRole,
    OpenAIProvider,
)


class Settings(_Settings):
    """Settings test wrapper that ignores the developer's dotenv file."""

    def __init__(self, **values: object) -> None:
        values.setdefault("_env_file", None)
        super().__init__(**values)


@pytest.fixture(autouse=True)
def isolate_settings_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)
    monkeypatch.setattr(
        "virtual_company.llm.openai_provider.get_settings",
        lambda: Settings(),
    )


def test_default_roles_resolve_to_openai_terra_and_luna() -> None:
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))

    research = registry.for_role(LLMRole.RESEARCH)
    extraction = registry.for_role(LLMRole.EXTRACTION)

    assert isinstance(research, OpenAIProvider)
    assert research._model == "gpt-6.1-terra"
    assert isinstance(extraction, OpenAIProvider)
    assert extraction._model == "gpt-6-luna"


def test_registry_applies_resolved_transport_settings_to_openai(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def create_client(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("virtual_company.llm.openai_provider.AsyncOpenAI", create_client)
    settings = Settings(
        openai_api_key=SecretStr("test-key"),
        openai_connect_timeout_seconds=3.5,
        openai_read_timeout_seconds=41,
        openai_max_retries=0,
    )

    provider = LLMRegistry(settings).for_role(LLMRole.RESEARCH)

    assert isinstance(provider, OpenAIProvider)
    timeout = captured["timeout"]
    assert timeout.connect == 3.5
    assert timeout.read == timeout.write == timeout.pool == 41
    assert captured["max_retries"] == 0


def test_research_source_ranking_settings_are_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(openai_api_key=SecretStr("test-key"))
    ranking = LLMRegistry(settings).for_role(LLMRole.RESEARCH_SOURCE_RANKING)
    assert isinstance(ranking, OpenAIProvider)
    assert ranking.model == "gpt-6-luna"
    assert ranking.reasoning_effort == "low"

    monkeypatch.setenv("OPENAI_RESEARCH_SOURCE_RANKING_MODEL", "ranking-model")
    monkeypatch.setenv("OPENAI_RESEARCH_SOURCE_RANKING_REASONING_EFFORT", "high")
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_research_model="query-model",
            openai_research_reasoning_effort="medium",
        )
    )
    ranking = registry.for_role(LLMRole.RESEARCH_SOURCE_RANKING)
    research = registry.for_role(LLMRole.RESEARCH)
    assert isinstance(ranking, OpenAIProvider)
    assert ranking.model == "ranking-model"
    assert ranking.reasoning_effort == "high"
    assert isinstance(research, OpenAIProvider)
    assert research.model == "query-model"
    assert research.reasoning_effort == "medium"


def test_research_source_ranking_supports_anthropic() -> None:
    settings = Settings(
        llm_research_provider="anthropic",
        openai_api_key=SecretStr("test-key"),
        anthropic_api_key=SecretStr("test-key"),
        anthropic_research_source_ranking_model="ranking-model",
    )
    ranking = LLMRegistry(settings).for_role(LLMRole.RESEARCH_SOURCE_RANKING)
    assert isinstance(ranking, AnthropicProvider)
    assert ranking.model == "ranking-model"

    settings.llm_research_source_ranking_provider = "openai"
    assert isinstance(
        LLMRegistry(settings).for_role(LLMRole.RESEARCH_SOURCE_RANKING),
        OpenAIProvider,
    )


def test_exploration_source_ranking_has_independent_provider_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    role = LLMRole.EXPLORATION_SOURCE_RANKING
    default = LLMRegistry(Settings(openai_api_key=SecretStr("test-key"))).for_role(role)
    assert isinstance(default, OpenAIProvider)
    assert default.model == "gpt-6.1-terra"
    assert default.reasoning_effort == "medium"

    monkeypatch.setenv("OPENAI_EXPLORATION_SOURCE_RANKING_MODEL", "exploration-ranker")
    monkeypatch.setenv("OPENAI_EXPLORATION_SOURCE_RANKING_REASONING_EFFORT", "high")
    monkeypatch.setenv("ANTHROPIC_EXPLORATION_SOURCE_RANKING_MODEL", "anthropic-ranker")
    settings = Settings(
        llm_provider="anthropic",
        llm_exploration_query_generation_provider="openai",
        llm_research_source_ranking_provider="openai",
        openai_api_key=SecretStr("test-key"),
        anthropic_api_key=SecretStr("test-key"),
    )
    inherited = LLMRegistry(settings).for_role(role)
    assert isinstance(inherited, AnthropicProvider)
    assert inherited.model == "anthropic-ranker"
    settings.llm_exploration_source_ranking_provider = "openai"
    registry = LLMRegistry(settings)
    configured = registry.for_role(role)
    assert isinstance(configured, OpenAIProvider)
    assert configured.model == "exploration-ranker"
    assert configured.reasoning_effort == "high"
    assert registry.for_role(LLMRole.EXPLORATION_QUERY_GENERATION).model == "gpt-6.1-terra"
    research_ranking = registry.for_role(LLMRole.RESEARCH_SOURCE_RANKING)
    assert research_ranking.model == "gpt-6-luna"
    assert research_ranking.reasoning_effort == "low"


def test_contact_source_ranking_role_defaults_and_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = SecretStr("test-key")
    role = LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING
    defaults = LLMRegistry(Settings(openai_api_key=secret))
    default = defaults.for_role(role)
    assert isinstance(default, OpenAIProvider)
    assert default.model == "gpt-6-luna"
    assert default.reasoning_effort == "medium"
    assert default._max_output_tokens == 4096

    monkeypatch.setenv("OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_MODEL", "source-model")
    monkeypatch.setenv("OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_REASONING_EFFORT", "high")
    monkeypatch.setenv("OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_MAX_OUTPUT_TOKENS", "2048")
    monkeypatch.setenv("ANTHROPIC_CONTACT_DISCOVERY_SOURCE_RANKING_MODEL", "source-sonnet")
    configured = LLMRegistry(Settings(openai_api_key=secret, anthropic_api_key=secret))
    ranking = configured.for_role(role)
    assert isinstance(ranking, OpenAIProvider)
    assert ranking.model == "source-model"
    assert ranking.reasoning_effort == "high"
    assert ranking._max_output_tokens == 2048
    for existing_role in (
        LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION,
        LLMRole.ENGAGEMENT_CONTACT_DISCOVERY,
        LLMRole.ENGAGEMENT_CONTACT_RANKING,
        LLMRole.EXPLORATION_SOURCE_RANKING,
    ):
        original = defaults.for_role(existing_role)
        resolved = configured.for_role(existing_role)
        assert isinstance(original, OpenAIProvider)
        assert isinstance(resolved, OpenAIProvider)
        assert resolved.model == original.model
        assert resolved.reasoning_effort == original.reasoning_effort
        assert resolved._max_output_tokens == original._max_output_tokens

    monkeypatch.setenv("LLM_CONTACT_DISCOVERY_SOURCE_RANKING_PROVIDER", "anthropic")
    configured = LLMRegistry(Settings(openai_api_key=secret, anthropic_api_key=secret))
    ranking = configured.for_role(role)
    assert isinstance(ranking, AnthropicProvider)
    assert ranking.model == "source-sonnet"
    assert isinstance(configured.for_role(LLMRole.ENGAGEMENT_CONTACT_RANKING), OpenAIProvider)

    monkeypatch.delenv("LLM_CONTACT_DISCOVERY_SOURCE_RANKING_PROVIDER")
    inherited = LLMRegistry(Settings(llm_provider="anthropic", anthropic_api_key=secret))
    assert isinstance(inherited.for_role(role), AnthropicProvider)


def test_contact_query_generation_has_independent_role_defaults_and_overrides() -> None:
    role = LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION
    settings = Settings(
        openai_api_key=SecretStr("test-key"),
        anthropic_api_key=SecretStr("test-key"),
        llm_engagement_contact_discovery_provider="anthropic",
        llm_extraction_provider="anthropic",
        openai_reasoning_effort="high",
    )
    registry = LLMRegistry(settings)
    default = registry.for_role(role)
    assert isinstance(default, OpenAIProvider)
    assert default.role == "engagement_contact_query_generation"
    assert default.model == "gpt-6-luna"
    assert default.reasoning_effort == "medium"

    settings.llm_provider = "anthropic"
    settings.llm_contact_discovery_query_generation_provider = ""
    inherited = registry.for_role(role)
    assert isinstance(inherited, AnthropicProvider)
    assert inherited.model == "claude-sonnet-5"

    settings.llm_contact_discovery_query_generation_provider = "openai"
    settings.openai_contact_discovery_query_generation_model = "custom-query-openai"
    settings.openai_contact_discovery_query_generation_reasoning_effort = "low"
    openai = registry.for_role(role)
    assert isinstance(openai, OpenAIProvider)
    assert openai.model == "custom-query-openai"
    assert openai.reasoning_effort == "low"

    settings.llm_provider = "openai"
    settings.llm_contact_discovery_query_generation_provider = "anthropic"
    settings.anthropic_contact_discovery_query_generation_model = "custom-query-anthropic"
    anthropic = registry.for_role(role)
    assert isinstance(anthropic, AnthropicProvider)
    assert anthropic.model == "custom-query-anthropic"
    assert registry.for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY).model == "claude-sonnet-5"


def test_contact_discovery_defaults_to_openai_luna_without_changing_other_roles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_REASONING_EFFORT", "low")
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))

    query_generation = registry.for_role(LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION)
    source_ranking = registry.for_role(LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING)
    contact_ranking = registry.for_role(LLMRole.ENGAGEMENT_CONTACT_RANKING)
    discovery = registry.for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)
    extraction = registry.for_role(LLMRole.EXTRACTION)
    strategy_generation = registry.for_role(LLMRole.ENGAGEMENT_STRATEGY_GENERATION)

    assert isinstance(query_generation, OpenAIProvider)
    assert query_generation.model == "gpt-6-luna"
    assert query_generation.reasoning_effort == "low"
    assert isinstance(source_ranking, OpenAIProvider)
    assert source_ranking.model == "gpt-6-luna"
    assert source_ranking.reasoning_effort == "medium"
    assert isinstance(contact_ranking, OpenAIProvider)
    assert contact_ranking.model == "gpt-6-luna"
    assert contact_ranking.reasoning_effort == "low"
    assert isinstance(discovery, OpenAIProvider)
    assert discovery.role == "engagement_contact_discovery"
    assert discovery.model == "gpt-6-luna"
    assert discovery.reasoning_effort == "medium"
    assert isinstance(extraction, OpenAIProvider)
    assert extraction.model == "gpt-6-luna"
    assert extraction.role == "extraction"
    assert isinstance(strategy_generation, OpenAIProvider)
    assert strategy_generation.model == "gpt-6.1-terra"


def test_outreach_generation_uses_global_reasoning_effort() -> None:
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))
    outreach = registry.for_role(LLMRole.ENGAGEMENT_OUTREACH_GENERATION)
    strategy = registry.for_role(LLMRole.ENGAGEMENT_STRATEGY_GENERATION)

    assert isinstance(outreach, OpenAIProvider)
    assert outreach.role == "engagement_outreach_generation"
    assert outreach.model == "gpt-6.1-terra"
    assert outreach._reasoning_effort is None
    assert strategy._reasoning_effort == "medium"

    configured = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_reasoning_effort="low",
            openai_research_reasoning_effort="high",
        )
    )
    assert configured.for_role(LLMRole.ENGAGEMENT_OUTREACH_GENERATION)._reasoning_effort == (
        "low"
    )
    assert configured.for_role(
        LLMRole.ENGAGEMENT_STRATEGY_GENERATION
    )._reasoning_effort == "medium"
    assert configured.for_role(LLMRole.RESEARCH)._reasoning_effort == "high"


def test_outreach_generation_supports_anthropic_provider_and_model_override() -> None:
    provider = LLMRegistry(
        Settings(
            anthropic_api_key=SecretStr("test-key"),
            llm_engagement_outreach_generation_provider="anthropic",
            anthropic_engagement_outreach_generation_model="outreach-model",
        )
    ).for_role(LLMRole.ENGAGEMENT_OUTREACH_GENERATION)

    assert isinstance(provider, AnthropicProvider)
    assert provider.role == "engagement_outreach_generation"
    assert provider.model == "outreach-model"


def test_outreach_generation_openai_model_override_is_role_specific() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_engagement_outreach_generation_model="custom-outreach-model",
            openai_engagement_strategy_generation_model="strategy-model",
        )
    )
    outreach = registry.for_role(LLMRole.ENGAGEMENT_OUTREACH_GENERATION)
    strategy = registry.for_role(LLMRole.ENGAGEMENT_STRATEGY_GENERATION)
    extraction = registry.for_role(LLMRole.EXTRACTION)

    assert outreach.model == "custom-outreach-model"
    assert strategy.model == "strategy-model"
    assert extraction.model == "gpt-6-luna"


def test_contact_discovery_provider_falls_back_to_extraction_then_global() -> None:
    extraction_override = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_provider="openai",
            llm_extraction_provider="anthropic",
        )
    )
    inherited_extraction_provider = extraction_override.for_role(
        LLMRole.ENGAGEMENT_CONTACT_DISCOVERY
    )
    assert isinstance(inherited_extraction_provider, AnthropicProvider)
    assert inherited_extraction_provider.model == "claude-sonnet-5"

    global_fallback = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_provider="anthropic",
            llm_exploration_query_generation_provider="openai",
        )
    )
    inherited_global_provider = global_fallback.for_role(
        LLMRole.ENGAGEMENT_CONTACT_DISCOVERY
    )
    assert isinstance(inherited_global_provider, AnthropicProvider)
    assert isinstance(
        global_fallback.for_role(LLMRole.EXPLORATION_QUERY_GENERATION), OpenAIProvider
    )


def test_contact_discovery_provider_override_is_independent_of_extraction() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_provider="openai",
            llm_extraction_provider="openai",
            llm_engagement_contact_discovery_provider="anthropic",
            anthropic_engagement_contact_discovery_model="contact-anthropic-model",
            anthropic_model="shared-anthropic-model",
        )
    )

    discovery = registry.for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)
    extraction = registry.for_role(LLMRole.EXTRACTION)

    assert isinstance(discovery, AnthropicProvider)
    assert discovery.model == "contact-anthropic-model"
    assert isinstance(extraction, OpenAIProvider)
    assert extraction.model == "gpt-6-luna"


def test_contact_discovery_openai_model_is_independent_of_extraction_model() -> None:
    dedicated = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_extraction_model="custom-extraction-model",
            openai_engagement_contact_discovery_model="custom-contact-model",
        )
    ).for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)
    fallback = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_extraction_model="custom-extraction-model",
        )
    ).for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)

    assert isinstance(dedicated, OpenAIProvider)
    assert dedicated.model == "custom-contact-model"
    assert isinstance(fallback, OpenAIProvider)
    assert fallback.model == "gpt-6-luna"


def test_contact_discovery_extraction_reasoning_effort_is_independent() -> None:
    default = LLMRegistry(
        Settings(openai_api_key=SecretStr("test-key"))
    ).for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)
    configured = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_engagement_contact_discovery_reasoning_effort="high",
        )
    ).for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)

    assert isinstance(default, OpenAIProvider)
    assert default.reasoning_effort == "medium"
    assert isinstance(configured, OpenAIProvider)
    assert configured.reasoning_effort == "high"


def test_contact_discovery_anthropic_model_is_independent_of_shared_model() -> None:
    dedicated = LLMRegistry(
        Settings(
            anthropic_api_key=SecretStr("test-key"),
            llm_engagement_contact_discovery_provider="anthropic",
            anthropic_model="shared-anthropic-model",
            anthropic_engagement_contact_discovery_model="contact-anthropic-model",
        )
    ).for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)
    fallback = LLMRegistry(
        Settings(
            anthropic_api_key=SecretStr("test-key"),
            llm_engagement_contact_discovery_provider="anthropic",
            anthropic_model="shared-anthropic-model",
        )
    ).for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY)

    assert isinstance(dedicated, AnthropicProvider)
    assert dedicated.model == "contact-anthropic-model"
    assert isinstance(fallback, AnthropicProvider)
    assert fallback.model == "claude-sonnet-5"


def test_qualification_fact_extraction_has_an_independent_model() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_qualification_fact_extraction_model="gpt-6.1-terra",
        )
    )

    qualification = registry.for_role(LLMRole.QUALIFICATION_FACT_EXTRACTION)
    extraction = registry.for_role(LLMRole.EXTRACTION)

    assert isinstance(qualification, OpenAIProvider)
    assert qualification._model == "gpt-6.1-terra"
    assert qualification.role == "qualification_fact_extraction"
    assert isinstance(extraction, OpenAIProvider)
    assert extraction._model == "gpt-6-luna"


def test_qualification_fact_extraction_keeps_its_dedicated_model() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_extraction_model="custom-extraction-model",
        )
    )

    provider = registry.for_role(LLMRole.QUALIFICATION_FACT_EXTRACTION)

    assert isinstance(provider, OpenAIProvider)
    assert provider._model == "gpt-6.1-terra"


def test_qualification_fact_extraction_rejects_missing_or_blank_dedicated_model() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(openai_qualification_fact_extraction_model=None)

    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_qualification_fact_extraction_model="",
        )
    )
    with pytest.raises(LLMConfigurationError, match="OPENAI_API_KEY and an OpenAI model"):
        registry.for_role(LLMRole.QUALIFICATION_FACT_EXTRACTION)


def test_qualification_fact_extraction_keeps_shared_anthropic_provider_override() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_extraction_provider="anthropic",
            openai_qualification_fact_extraction_model="gpt-6.1-terra",
            anthropic_model="custom-anthropic-model",
        )
    )

    qualification = registry.for_role(LLMRole.QUALIFICATION_FACT_EXTRACTION)
    extraction = registry.for_role(LLMRole.EXTRACTION)

    assert isinstance(qualification, AnthropicProvider)
    assert qualification._model == "custom-anthropic-model"
    assert qualification.role == "qualification_fact_extraction"
    assert isinstance(extraction, AnthropicProvider)


def test_qualification_role_uses_generic_openai_limits_and_reasoning() -> None:
    provider = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_max_output_tokens=12_345,
            openai_research_max_output_tokens=1_234,
            openai_reasoning_effort="low",
            openai_research_reasoning_effort="high",
        )
    ).for_role(LLMRole.QUALIFICATION_FACT_EXTRACTION)

    assert isinstance(provider, OpenAIProvider)
    assert provider._max_output_tokens == 12_345
    assert provider._reasoning_effort == "low"


def test_obligation_generation_has_an_independent_reasoning_model() -> None:
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))

    generator = registry.for_role(LLMRole.OBLIGATION_GENERATION)

    assert isinstance(generator, OpenAIProvider)
    assert generator._model == "gpt-6.1-terra"
    assert generator.role == "obligation_generation"


def test_obligation_generation_provider_and_model_can_be_overridden() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_obligation_generation_provider="anthropic",
            anthropic_obligation_generation_model="custom-reasoning-model",
        )
    )

    generator = registry.for_role(LLMRole.OBLIGATION_GENERATION)

    assert isinstance(generator, AnthropicProvider)
    assert generator._model == "custom-reasoning-model"
    assert isinstance(registry.for_role(LLMRole.EXTRACTION), OpenAIProvider)


def test_exploration_query_generation_has_an_independent_model() -> None:
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))

    generator = registry.for_role(LLMRole.EXPLORATION_QUERY_GENERATION)

    assert isinstance(generator, OpenAIProvider)
    assert generator._model == "gpt-6.1-terra"
    assert generator.role == "exploration_query_generation"


def test_exploration_query_provider_and_model_can_be_overridden() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_exploration_query_generation_provider="anthropic",
            anthropic_exploration_query_generation_model="custom-query-model",
        )
    )

    generator = registry.for_role(LLMRole.EXPLORATION_QUERY_GENERATION)

    assert isinstance(generator, AnthropicProvider)
    assert generator._model == "custom-query-model"
    assert isinstance(registry.for_role(LLMRole.OBLIGATION_GENERATION), OpenAIProvider)


def test_exploration_evidence_extraction_defaults_to_luna_independently() -> None:
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))

    provider = registry.for_role(LLMRole.EXPLORATION_EVIDENCE_EXTRACTION)

    assert isinstance(provider, OpenAIProvider)
    assert provider._model == "gpt-6-luna"
    assert provider.role == "exploration_evidence_extraction"


def test_exploration_fact_extraction_defaults_to_terra_independently() -> None:
    registry = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))

    provider = registry.for_role(LLMRole.EXPLORATION_FACT_EXTRACTION)

    assert isinstance(provider, OpenAIProvider)
    assert provider._model == "gpt-6.1-terra"
    assert provider.role == "exploration_fact_extraction"
    assert registry.for_role(LLMRole.EXPLORATION_EVIDENCE_EXTRACTION)._model == (
        "gpt-6-luna"
    )


def test_exploration_fact_provider_and_models_are_independently_configurable() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_exploration_fact_extraction_provider="anthropic",
            anthropic_exploration_fact_extraction_model="custom-fact-model",
        )
    )

    provider = registry.for_role(LLMRole.EXPLORATION_FACT_EXTRACTION)

    assert isinstance(provider, AnthropicProvider)
    assert provider._model == "custom-fact-model"
    assert isinstance(
        registry.for_role(LLMRole.EXPLORATION_EVIDENCE_EXTRACTION), OpenAIProvider
    )


def test_exploration_hypothesis_generation_has_independent_defaults_and_overrides() -> None:
    default_registry = LLMRegistry(Settings(openai_api_key=SecretStr("openai-key")))
    default_provider = default_registry.for_role(
        LLMRole.EXPLORATION_HYPOTHESIS_GENERATION
    )
    assert isinstance(default_provider, OpenAIProvider)
    assert default_provider._model == "gpt-6.1-terra"
    assert default_provider.role == "exploration_hypothesis_generation"

    overridden = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_exploration_hypothesis_generation_provider="anthropic",
            anthropic_exploration_hypothesis_generation_model="custom-hypothesis-model",
        )
    ).for_role(LLMRole.EXPLORATION_HYPOTHESIS_GENERATION)
    assert isinstance(overridden, AnthropicProvider)
    assert overridden._model == "custom-hypothesis-model"


def test_engagement_strategy_generation_has_independent_provider_and_model():
    default_registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            openai_reasoning_effort="high",
        )
    )
    default = default_registry.for_role(LLMRole.ENGAGEMENT_STRATEGY_GENERATION)
    assert isinstance(default, OpenAIProvider)
    assert default._model == "gpt-6.1-terra"
    assert default.role == "engagement_strategy_generation"
    assert default._reasoning_effort == "medium"
    assert (
        default_registry.for_role(LLMRole.ENGAGEMENT_OUTREACH_GENERATION)._reasoning_effort
        == "high"
    )

    overridden = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_engagement_strategy_generation_provider="anthropic",
            anthropic_engagement_strategy_generation_model="custom-engagement-model",
            openai_engagement_strategy_generation_reasoning_effort="medium",
        )
    ).for_role(LLMRole.ENGAGEMENT_STRATEGY_GENERATION)
    assert isinstance(overridden, AnthropicProvider)
    assert overridden._model == "custom-engagement-model"


def test_exploration_openai_defaults_refresh_without_changing_research_or_overrides() -> None:
    default = LLMRegistry(Settings(openai_api_key=SecretStr("test-key")))
    assert default.for_role(LLMRole.RESEARCH)._model == "gpt-6.1-terra"
    assert default.for_role(LLMRole.OBLIGATION_GENERATION)._model == "gpt-6.1-terra"
    assert default.for_role(LLMRole.EXPLORATION_QUERY_GENERATION)._model == (
        "gpt-6.1-terra"
    )
    assert default.for_role(LLMRole.EXPLORATION_EVIDENCE_EXTRACTION)._model == (
        "gpt-6-luna"
    )
    assert default.for_role(LLMRole.EXPLORATION_FACT_EXTRACTION)._model == (
        "gpt-6.1-terra"
    )

    override = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_exploration_query_generation_model="explicit-query-model",
        )
    )
    assert override.for_role(LLMRole.EXPLORATION_QUERY_GENERATION)._model == (
        "explicit-query-model"
    )


def test_exploration_fact_anthropic_default_and_global_provider_fallback() -> None:
    registry = LLMRegistry(
        Settings(
            llm_provider="anthropic",
            anthropic_api_key=SecretStr("anthropic-key"),
        )
    )

    provider = registry.for_role(LLMRole.EXPLORATION_FACT_EXTRACTION)

    assert isinstance(provider, AnthropicProvider)
    assert provider._model == "claude-sonnet-5"


def test_exploration_evidence_provider_and_models_are_independently_configurable() -> (
    None
):
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_exploration_evidence_extraction_provider="anthropic",
            anthropic_exploration_evidence_extraction_model="custom-extraction-model",
        )
    )

    provider = registry.for_role(LLMRole.EXPLORATION_EVIDENCE_EXTRACTION)

    assert isinstance(provider, AnthropicProvider)
    assert provider._model == "custom-extraction-model"
    assert isinstance(registry.for_role(LLMRole.RESEARCH), OpenAIProvider)


def test_anthropic_configuration_resolves_sonnet_for_research() -> None:
    registry = LLMRegistry(
        Settings(
            llm_provider="anthropic",
            anthropic_api_key=SecretStr("test-key"),
        )
    )

    provider = registry.for_role(LLMRole.RESEARCH)

    assert isinstance(provider, AnthropicProvider)
    assert provider._model == "claude-sonnet-5"


def test_role_override_can_select_anthropic_without_changing_global_provider() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("openai-key"),
            anthropic_api_key=SecretStr("anthropic-key"),
            llm_extraction_provider="anthropic",
        )
    )

    assert isinstance(registry.for_role(LLMRole.RESEARCH), OpenAIProvider)
    assert isinstance(registry.for_role(LLMRole.EXTRACTION), AnthropicProvider)


def test_openai_limits_resolve_by_role_and_follow_model_configuration() -> None:
    registry = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_research_model="custom-openai-model",
            openai_max_output_tokens=24_000,
            openai_research_max_output_tokens=4_096,
            openai_reasoning_effort="low",
            openai_research_reasoning_effort="high",
        )
    )

    research = registry.for_role(LLMRole.RESEARCH)
    extraction = registry.for_role(LLMRole.EXTRACTION)

    assert isinstance(research, OpenAIProvider)
    assert research.model == "custom-openai-model"
    assert research._max_output_tokens == 4_096
    assert research._reasoning_effort == "high"
    assert isinstance(extraction, OpenAIProvider)
    assert extraction._max_output_tokens == 24_000
    assert extraction._reasoning_effort == "low"


def test_blank_research_output_limit_falls_back_to_global_limit() -> None:
    provider = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_max_output_tokens=12_000,
            openai_research_max_output_tokens=None,
        )
    ).for_role(LLMRole.RESEARCH)

    assert isinstance(provider, OpenAIProvider)
    assert provider._max_output_tokens == 12_000


def test_openai_reasoning_is_omitted_when_no_effort_is_configured() -> None:
    provider = LLMRegistry(
        Settings(
            openai_api_key=SecretStr("test-key"),
            openai_reasoning_effort=None,
            openai_research_reasoning_effort=None,
        )
    ).for_role(LLMRole.RESEARCH)

    assert isinstance(provider, OpenAIProvider)
    assert provider._reasoning_effort is None


def test_unknown_provider_fails_clearly() -> None:
    registry = LLMRegistry(Settings(llm_provider="unknown"))

    with pytest.raises(LLMConfigurationError, match="Unsupported LLM provider"):
        registry.for_role(LLMRole.RESEARCH)


def test_selected_provider_requires_its_api_key() -> None:
    registry = LLMRegistry(Settings(llm_provider="anthropic"))

    with pytest.raises(LLMConfigurationError, match="ANTHROPIC_API_KEY"):
        registry.for_role(LLMRole.RESEARCH)


def test_contact_ranking_settings_are_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ranking_role = LLMRole.ENGAGEMENT_CONTACT_RANKING
    keys = {"openai_api_key": SecretStr("test"), "anthropic_api_key": SecretStr("test")}
    ranking = LLMRegistry(Settings(**keys)).for_role(ranking_role)
    assert isinstance(ranking, OpenAIProvider)
    assert (ranking.role, ranking.model, ranking.reasoning_effort) == (
        "engagement_contact_ranking",
        "gpt-6-luna",
        "low",
    )
    inherited = LLMRegistry(Settings(llm_provider="anthropic", **keys)).for_role(
        ranking_role
    )
    assert isinstance(inherited, AnthropicProvider)
    assert inherited.model == "claude-sonnet-5"

    monkeypatch.setenv("LLM_CONTACT_DISCOVERY_RANKING_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_CONTACT_DISCOVERY_RANKING_MODEL", "ranking-openai")
    monkeypatch.setenv("OPENAI_CONTACT_DISCOVERY_RANKING_REASONING_EFFORT", "high")
    monkeypatch.setenv("ANTHROPIC_CONTACT_DISCOVERY_RANKING_MODEL", "ranking-anthropic")
    registry = LLMRegistry(Settings(llm_provider="anthropic", **keys))
    ranking = registry.for_role(ranking_role)
    assert isinstance(ranking, OpenAIProvider)
    assert (ranking.model, ranking.reasoning_effort) == ("ranking-openai", "high")
    assert (
        registry.for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY).model
        == "claude-sonnet-5"
    )
    assert (
        registry.for_role(LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION).model
        == "claude-sonnet-5"
    )

    monkeypatch.setenv("LLM_CONTACT_DISCOVERY_RANKING_PROVIDER", "anthropic")
    registry = LLMRegistry(Settings(**keys))
    ranking = registry.for_role(ranking_role)
    assert isinstance(ranking, AnthropicProvider)
    assert ranking.model == "ranking-anthropic"
    assert registry.for_role(LLMRole.ENGAGEMENT_CONTACT_DISCOVERY).model == "gpt-6-luna"


@pytest.mark.parametrize("provider_name", ["openai", "anthropic"])
@pytest.mark.asyncio
async def test_contact_ranking_schema_through_provider_adapter(
    provider_name: str,
) -> None:
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from anthropic import transform_schema
    from openai.lib._pydantic import to_strict_json_schema

    from virtual_company.llm import InstrumentedLLMProvider
    from virtual_company.workflows.engagement.prompts import (
        contact_ranking_system_prompt,
    )
    from virtual_company.workflows.engagement.schemas import ContactRanking

    parsed = ContactRanking.model_validate(
        {
            "ranked_contacts": [
                {"contact_ref": "c2", "reason": "Direct integration evaluation fit."},
                {"contact_ref": "c1", "reason": "Could support implementation."},
            ]
        }
    )
    role = LLMRole.ENGAGEMENT_CONTACT_RANKING.value
    client = MagicMock()
    if provider_name == "openai":
        raw_response = MagicMock()
        raw_response.parse.return_value = SimpleNamespace(output_parsed=parsed)
        parse = client.responses.with_raw_response.parse = AsyncMock(
            return_value=raw_response
        )
        adapter = OpenAIProvider(
            api_key="test",
            model="gpt-6-luna",
            role=role,
            client=client,
            reasoning_effort="low",
        )
        schema_parameter, schema_transform = "text_format", to_strict_json_schema
    else:
        parse = client.messages.parse = AsyncMock(
                return_value=SimpleNamespace(parsed_output=parsed, stop_reason="end_turn")
        )
        adapter = AnthropicProvider(
            api_key="test",
            model="claude-sonnet-5",
            role=role,
            client=client,
        )
        schema_parameter, schema_transform = "output_format", transform_schema

    telemetry = MagicMock()
    provider = InstrumentedLLMProvider(adapter, telemetry, capture_io=False)
    result = await provider.generate_structured(
        system_prompt=contact_ranking_system_prompt(),
        user_prompt="{}",
        response_model=ContactRanking,
    )

    assert result is parsed
    parse.assert_awaited_once()
    schema = schema_transform(parse.await_args.kwargs[schema_parameter])
    assert schema["required"] == ["ranked_contacts"]
    assert schema["additionalProperties"] is False
    assert schema["$defs"]["RankedContactEntry"]["required"] == [
        "contact_ref",
        "reason",
    ]
    assert schema["$defs"]["RankedContactEntry"]["additionalProperties"] is False
    assert telemetry.event.call_args.args == ("llm_request_completed",)
    assert telemetry.event.call_args.kwargs["role"] == role
    assert telemetry.event.call_args.kwargs["provider"] == provider_name
