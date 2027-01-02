"""Configuration-based construction and selection of LLM providers."""

from __future__ import annotations

from virtual_company.config import Settings, get_settings
from virtual_company.llm.anthropic_provider import AnthropicProvider
from virtual_company.llm.base import LLMConfigurationError, LLMProvider
from virtual_company.llm.openai_provider import OpenAIProvider
from virtual_company.llm.roles import LLMRole


def create_llm_provider(
        *,
        provider: str,
        model: str,
        api_key: object,
        role: LLMRole,
        max_output_tokens: int | None = None,
        reasoning_effort: str | None = None,
        settings: Settings | None = None,
) -> LLMProvider:
    """Construct one provider without exposing provider selection to workflows."""
    normalized_provider = provider.lower()
    if normalized_provider == "openai":
        return OpenAIProvider(
            api_key=api_key,
            model=model,
            role=role.value,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
            settings=settings,
        )
    if normalized_provider == "anthropic":
        return AnthropicProvider(api_key=api_key, model=model, role=role.value)
    raise LLMConfigurationError(
        f"Unsupported LLM provider {provider!r}; expected 'openai' or 'anthropic'"
    )


class LLMRegistry:
    """Resolve configured providers for application workload roles."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def for_role(self, role: LLMRole) -> LLMProvider:
        """Return the provider configured for one workload role."""
        provider = self._provider_for_role(role)
        if provider == "openai":
            return create_llm_provider(
                provider=provider,
                model=self._openai_model_for_role(role),
                api_key=self._settings.openai_api_key,
                role=role,
                max_output_tokens=self._openai_max_output_tokens_for_role(role),
                reasoning_effort=self._openai_reasoning_effort_for_role(role),
                settings=self._settings,
            )
        if provider == "anthropic":
            return create_llm_provider(
                provider=provider,
                model=self._anthropic_model_for_role(role),
                api_key=self._settings.anthropic_api_key,
                role=role,
            )
        raise LLMConfigurationError(
            f"Unsupported LLM provider {provider!r}; expected 'openai' or 'anthropic'"
        )

    def _provider_for_role(self, role: LLMRole) -> str:
        if role is LLMRole.RESEARCH_SOURCE_RANKING:
            return (
                self._settings.llm_research_source_ranking_provider
                or self._settings.llm_research_provider
                or self._settings.llm_provider
            ).lower()
        if role is LLMRole.RESEARCH:
            return (
                    self._settings.llm_research_provider or self._settings.llm_provider
            ).lower()
        if role is LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION:
            return (
                self._settings.llm_contact_discovery_query_generation_provider
                or self._settings.llm_provider
            ).lower()
        if role is LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING:
            return (
                self._settings.llm_contact_discovery_source_ranking_provider
                or self._settings.llm_provider
            ).lower()
        if role is LLMRole.ENGAGEMENT_CONTACT_RANKING:
            return (
                self._settings.llm_contact_discovery_ranking_provider
                or self._settings.llm_provider
            ).lower()
        if role is LLMRole.ENGAGEMENT_CONTACT_DISCOVERY:
            return (
                    self._settings.llm_engagement_contact_discovery_provider
                    or self._settings.llm_extraction_provider
                    or self._settings.llm_provider
            ).lower()
        if role is LLMRole.ENGAGEMENT_OUTREACH_GENERATION:
            return (
                    self._settings.llm_engagement_outreach_generation_provider
                    or self._settings.llm_provider
            ).lower()
        if role in {
            LLMRole.EXTRACTION,
            LLMRole.QUALIFICATION_FACT_EXTRACTION,
        }:
            return (
                    self._settings.llm_extraction_provider or self._settings.llm_provider
            ).lower()
        if role is LLMRole.OBLIGATION_GENERATION:
            return (
                    self._settings.llm_obligation_generation_provider
                    or self._settings.llm_provider
            ).lower()
        if role is LLMRole.EXPLORATION_SOURCE_RANKING:
            return (
                self._settings.llm_exploration_source_ranking_provider
                or self._settings.llm_provider
            ).lower()
        if role is LLMRole.EXPLORATION_EVIDENCE_EXTRACTION:
            return (
                    self._settings.llm_exploration_evidence_extraction_provider
                    or self._settings.llm_provider
            ).lower()
        if role is LLMRole.EXPLORATION_FACT_EXTRACTION:
            return (
                    self._settings.llm_exploration_fact_extraction_provider
                    or self._settings.llm_provider
            ).lower()
        if role is LLMRole.EXPLORATION_HYPOTHESIS_GENERATION:
            return (
                    self._settings.llm_exploration_hypothesis_generation_provider
                    or self._settings.llm_provider
            ).lower()
        if role is LLMRole.ENGAGEMENT_STRATEGY_GENERATION:
            return (
                    self._settings.llm_engagement_strategy_generation_provider
                    or self._settings.llm_provider
            ).lower()
        return (
                self._settings.llm_exploration_query_generation_provider
                or self._settings.llm_provider
        ).lower()

    def _openai_model_for_role(self, role: LLMRole) -> str:
        if role is LLMRole.RESEARCH_SOURCE_RANKING:
            return self._settings.openai_research_source_ranking_model
        if role is LLMRole.RESEARCH:
            return self._settings.openai_research_model
        if role is LLMRole.EXTRACTION:
            return self._settings.openai_extraction_model
        if role is LLMRole.QUALIFICATION_FACT_EXTRACTION:
            return self._settings.openai_qualification_fact_extraction_model
        if role is LLMRole.OBLIGATION_GENERATION:
            return self._settings.openai_obligation_generation_model
        if role is LLMRole.EXPLORATION_SOURCE_RANKING:
            return self._settings.openai_exploration_source_ranking_model
        if role is LLMRole.EXPLORATION_EVIDENCE_EXTRACTION:
            return self._settings.openai_exploration_evidence_extraction_model
        if role is LLMRole.EXPLORATION_FACT_EXTRACTION:
            return self._settings.openai_exploration_fact_extraction_model
        if role is LLMRole.EXPLORATION_HYPOTHESIS_GENERATION:
            return self._settings.openai_exploration_hypothesis_generation_model
        if role is LLMRole.ENGAGEMENT_STRATEGY_GENERATION:
            return self._settings.openai_engagement_strategy_generation_model
        if role is LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION:
            return self._settings.openai_contact_discovery_query_generation_model
        if role is LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING:
            return self._settings.openai_contact_discovery_source_ranking_model
        if role is LLMRole.ENGAGEMENT_CONTACT_RANKING:
            return self._settings.openai_contact_discovery_ranking_model
        if role is LLMRole.ENGAGEMENT_CONTACT_DISCOVERY:
            return self._settings.openai_engagement_contact_discovery_model
        if role is LLMRole.ENGAGEMENT_OUTREACH_GENERATION:
            return self._settings.openai_engagement_outreach_generation_model
        return self._settings.openai_exploration_query_generation_model

    def _openai_max_output_tokens_for_role(self, role: LLMRole) -> int:
        if role is LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING:
            return self._settings.openai_contact_discovery_source_ranking_max_output_tokens
        if (
                role is LLMRole.RESEARCH
                and self._settings.openai_research_max_output_tokens is not None
        ):
            return self._settings.openai_research_max_output_tokens
        return self._settings.openai_max_output_tokens

    def _openai_reasoning_effort_for_role(self, role: LLMRole) -> str | None:
        if role is LLMRole.ENGAGEMENT_STRATEGY_GENERATION:
            return self._settings.openai_engagement_strategy_generation_reasoning_effort
        if role is LLMRole.ENGAGEMENT_CONTACT_DISCOVERY:
            return self._settings.openai_engagement_contact_discovery_reasoning_effort
        if role is LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION:
            return self._settings.openai_contact_discovery_query_generation_reasoning_effort
        if role is LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING:
            return self._settings.openai_contact_discovery_source_ranking_reasoning_effort
        if role is LLMRole.ENGAGEMENT_CONTACT_RANKING:
            return self._settings.openai_contact_discovery_ranking_reasoning_effort
        if role is LLMRole.RESEARCH_SOURCE_RANKING:
            return self._settings.openai_research_source_ranking_reasoning_effort
        if role is LLMRole.EXPLORATION_SOURCE_RANKING:
            return self._settings.openai_exploration_source_ranking_reasoning_effort
        if (
                role is LLMRole.RESEARCH
                and self._settings.openai_research_reasoning_effort is not None
        ):
            return self._settings.openai_research_reasoning_effort
        return self._settings.openai_reasoning_effort

    def _anthropic_model_for_role(self, role: LLMRole) -> str:
        if role is LLMRole.RESEARCH_SOURCE_RANKING:
            return self._settings.anthropic_research_source_ranking_model
        if role is LLMRole.OBLIGATION_GENERATION:
            return self._settings.anthropic_obligation_generation_model
        if role is LLMRole.EXPLORATION_QUERY_GENERATION:
            return self._settings.anthropic_exploration_query_generation_model
        if role is LLMRole.EXPLORATION_SOURCE_RANKING:
            return self._settings.anthropic_exploration_source_ranking_model
        if role is LLMRole.EXPLORATION_EVIDENCE_EXTRACTION:
            return self._settings.anthropic_exploration_evidence_extraction_model
        if role is LLMRole.EXPLORATION_FACT_EXTRACTION:
            return self._settings.anthropic_exploration_fact_extraction_model
        if role is LLMRole.EXPLORATION_HYPOTHESIS_GENERATION:
            return self._settings.anthropic_exploration_hypothesis_generation_model
        if role is LLMRole.ENGAGEMENT_STRATEGY_GENERATION:
            return self._settings.anthropic_engagement_strategy_generation_model
        if role is LLMRole.ENGAGEMENT_CONTACT_QUERY_GENERATION:
            return self._settings.anthropic_contact_discovery_query_generation_model
        if role is LLMRole.ENGAGEMENT_CONTACT_SOURCE_RANKING:
            return self._settings.anthropic_contact_discovery_source_ranking_model
        if role is LLMRole.ENGAGEMENT_CONTACT_RANKING:
            return self._settings.anthropic_contact_discovery_ranking_model
        if role is LLMRole.ENGAGEMENT_CONTACT_DISCOVERY:
            return self._settings.anthropic_engagement_contact_discovery_model
        if role is LLMRole.ENGAGEMENT_OUTREACH_GENERATION:
            return self._settings.anthropic_engagement_outreach_generation_model
        return self._settings.anthropic_model
