"""Application-level LLM workload roles."""

from enum import StrEnum


class LLMRole(StrEnum):
    """Select an explicitly configured LLM workload."""

    RESEARCH = "research"
    RESEARCH_SOURCE_RANKING = "research_source_ranking"
    EXTRACTION = "extraction"
    QUALIFICATION_FACT_EXTRACTION = "qualification_fact_extraction"
    OBLIGATION_GENERATION = "obligation_generation"
    EXPLORATION_QUERY_GENERATION = "exploration_query_generation"
    EXPLORATION_SOURCE_RANKING = "exploration_source_ranking"
    EXPLORATION_EVIDENCE_EXTRACTION = "exploration_evidence_extraction"
    EXPLORATION_FACT_EXTRACTION = "exploration_fact_extraction"
    EXPLORATION_HYPOTHESIS_GENERATION = "exploration_hypothesis_generation"
    ENGAGEMENT_STRATEGY_GENERATION = "engagement_strategy_generation"
    ENGAGEMENT_CONTACT_QUERY_GENERATION = "engagement_contact_query_generation"
    ENGAGEMENT_CONTACT_SOURCE_RANKING = "engagement_contact_source_ranking"
    ENGAGEMENT_CONTACT_DISCOVERY = "engagement_contact_discovery"
    ENGAGEMENT_CONTACT_RANKING = "engagement_contact_ranking"
    ENGAGEMENT_OUTREACH_GENERATION = "engagement_outreach_generation"
