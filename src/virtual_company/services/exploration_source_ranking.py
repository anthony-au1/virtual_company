"""Prioritize unique Exploration sources using search metadata."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel, ValidationError

from virtual_company.llm import LLMProvider, LLMRole
from virtual_company.llm.source_ranking import RankedCompanySource, RankedCompanySources
from virtual_company.observability import Observability
from virtual_company.services.exploration_query_generator import (
    ExplorationQueryCompanyContext,
)
from virtual_company.services.exploration_search import ExplorationSearchResultItem
from virtual_company.utils.url_normalization import sanitize_observability_url
from virtual_company.workflows.exploration.prompts import (
    RANK_EXPLORATION_SOURCES_PROMPT,
    rank_exploration_sources_system_prompt,
    rank_exploration_sources_user_prompt,
)


@dataclass(frozen=True)
class ExplorationSourceRankingContext:
    company: ExplorationQueryCompanyContext
    business_context: str
    obligation: str


async def rank_exploration_sources(
    eligible: list[ExplorationSearchResultItem],
    context: ExplorationSourceRankingContext,
    *,
    source_limit: int,
    provider: LLMProvider | None,
    timeout_seconds: float,
    observability: Observability,
) -> list[ExplorationSearchResultItem]:
    """Return the full candidate order for selection and fetch backfill."""
    started = perf_counter()
    llm_metadata = {
        "capability": LLMRole.EXPLORATION_SOURCE_RANKING.value,
        "provider": getattr(provider, "provider", None),
        "model": getattr(provider, "model", None),
        "reasoning_effort": (
            getattr(provider, "reasoning_effort", None) or "provider_default"
            if provider is not None
            else None
        ),
        "prompt_name": RANK_EXPLORATION_SOURCES_PROMPT.name,
        "prompt_version": RANK_EXPLORATION_SOURCES_PROMPT.version,
    }
    status = "skipped"
    failure_reason = None
    error_type = None
    ranked: list[RankedCompanySource] = []
    candidates = {
        f"s{index}": item for index, item in enumerate(eligible, start=1)
    }
    if len(eligible) > source_limit:
        status = "fallback"
        if provider is None:
            failure_reason = "provider_configuration"
        else:
            try:
                with observability.context(**llm_metadata):
                    async with asyncio.timeout(timeout_seconds):
                        response = await provider.generate_structured(
                            system_prompt=rank_exploration_sources_system_prompt(),
                            user_prompt=rank_exploration_sources_user_prompt(
                                context.company,
                                context.business_context,
                                context.obligation,
                                source_limit,
                                {
                                    ref: item.model_dump()
                                    for ref, item in candidates.items()
                                },
                            ),
                            response_model=RankedCompanySources,
                        )
                raw = response.model_dump() if isinstance(response, BaseModel) else response
                order = RankedCompanySources.model_validate(raw).ranked_candidates
                ids = [entry.candidate_id for entry in order]
                if len(ids) == len(candidates) and set(ids) == candidates.keys():
                    ranked = order
                    status = "ranked"
                else:
                    failure_reason = "invalid_candidate_order"
            except Exception as error:
                # Cancellation is a BaseException and continues to the workflow.
                error_type = type(error).__name__
                if isinstance(error, TimeoutError):
                    failure_reason = "timeout"
                elif isinstance(error, ValidationError):
                    failure_reason = "invalid_response"
                else:
                    failure_reason = "ranking_failed"

    observability.event(
        "exploration_source_ranking_completed",
        **llm_metadata,
        eligible_candidate_count=len(eligible),
        source_limit=source_limit,
        selected_source_count=min(len(eligible), source_limit),
        status=status,
        failure_reason=failure_reason,
        error_type=error_type,
        duration_ms=int((perf_counter() - started) * 1000),
        ranked_candidate_count=len(ranked),
        ranked_candidates=[
            {
                "candidate_id": entry.candidate_id,
                "url": sanitize_observability_url(candidates[entry.candidate_id].url),
                "rank": index,
                "preferred": index <= source_limit,
                "reason": entry.reason[:300],
            }
            for index, entry in enumerate(ranked, start=1)
        ],
    )
    return [candidates[entry.candidate_id] for entry in ranked] if ranked else eligible
