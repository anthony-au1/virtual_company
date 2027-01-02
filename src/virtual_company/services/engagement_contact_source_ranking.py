"""Order Contact Discovery sources by their search metadata before fetching."""

import asyncio
import json
from collections.abc import Iterable
from time import perf_counter

from pydantic import BaseModel, ValidationError

from virtual_company.domain.engagement.dtos import TargetRoleInput
from virtual_company.llm import (
    LLMConfigurationError,
    LLMError,
    LLMProvider,
    LLMResponseError,
)
from virtual_company.llm.source_ranking import RankedCompanySources
from virtual_company.observability import Observability
from virtual_company.tools.web_search import SearchResult
from virtual_company.workflows.engagement.prompts import (
    CONTACT_SOURCE_RANKING_PROMPT,
    contact_source_ranking_system_prompt,
    contact_source_ranking_user_prompt,
)


async def rank_contact_sources(
    eligible: list[SearchResult],
    *,
    company_name: str,
    domain: str | None,
    roles: Iterable[TargetRoleInput],
    source_limit: int,
    provider: LLMProvider,
    timeout_seconds: float,
    observability: Observability,
) -> list[SearchResult]:
    """Return a validated full ordering or the original round-robin order."""
    started = perf_counter()
    metadata = {
        "prompt_name": CONTACT_SOURCE_RANKING_PROMPT.name,
        "prompt_version": CONTACT_SOURCE_RANKING_PROMPT.version,
        "provider": getattr(provider, "provider", None),
        "model": getattr(provider, "model", None),
        "reasoning_effort": getattr(provider, "reasoning_effort", None)
        or "provider_default",
    }
    status = "skipped"
    fallback_reason = None
    ordered = eligible
    if len(eligible) > source_limit:
        candidates = {f"s{index}": source for index, source in enumerate(eligible, 1)}
        company = {"name": company_name}
        if domain is not None:
            company["domain"] = domain
        user_prompt = contact_source_ranking_user_prompt(
            {
                "company": company,
                "target_roles": [
                    {"role": role.role, "priority": role.priority} for role in roles
                ],
                "source_limit": source_limit,
                "candidates": {
                    ref: {
                        "url": source.url,
                        "title": source.title,
                        "snippet": source.snippet,
                    }
                    for ref, source in candidates.items()
                },
            }
        )
        status = "fallback"
        try:
            with observability.context(**metadata):
                async with asyncio.timeout(timeout_seconds):
                    response = await provider.generate_structured(
                        system_prompt=contact_source_ranking_system_prompt(),
                        user_prompt=user_prompt,
                        response_model=RankedCompanySources,
                    )
            raw = response.model_dump() if isinstance(response, BaseModel) else response
            result = RankedCompanySources.model_validate(raw)
        except TimeoutError:
            fallback_reason = "timeout"
        except (ValidationError, json.JSONDecodeError, LLMResponseError):
            fallback_reason = "structured_output"
        except LLMConfigurationError:
            raise
        except LLMError:
            fallback_reason = "provider_failure"
        else:
            refs = [entry.candidate_id for entry in result.ranked_candidates]
            if len(refs) == len(candidates) and set(refs) == candidates.keys():
                ordered = [candidates[ref] for ref in refs]
                status = "ranked"
            else:
                fallback_reason = "invalid_permutation"
    observability.event(
        "engagement_contact_source_ranking_completed",
        **metadata,
        status=status,
        eligible_candidate_count=len(eligible),
        source_limit=source_limit,
        selected_source_count=min(len(eligible), source_limit),
        fallback_reason=fallback_reason,
        duration_ms=int((perf_counter() - started) * 1000),
    )
    return ordered
