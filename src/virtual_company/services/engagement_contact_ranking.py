"""Order the grounded, deduplicated Contact Discovery candidates."""

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel, ValidationError

from virtual_company.domain.engagement.dtos import ContactCreate
from virtual_company.llm import (
    LLMConfigurationError,
    LLMError,
    LLMProvider,
    LLMResponseError,
)
from virtual_company.observability import get_observability
from virtual_company.services.engagement_contact_matching import (
    GroundedContactCandidate,
)
from virtual_company.workflows.engagement.prompts import (
    CONTACT_RANKING_PROMPT,
    contact_ranking_system_prompt,
)
from virtual_company.workflows.engagement.schemas import (
    ContactRanking,
    RankedContactEntry,
)

_RANKING_TIMEOUT_SECONDS = 60
_CONTACT_DETAILS = re.compile(
    r"(?:https?://)?(?:[\w-]+\.)*linkedin\.com/in/[^\s<>\"']+"
    r"|(?:mailto:)?[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ContactRankingSummary:
    eligible_candidate_count: int
    executed: bool
    provider: str | None
    model: str | None
    skip_reason: str | None
    validation_outcome: str
    fallback_used: bool
    fallback_category: str | None
    selected_contact_count: int
    duration_ms: int


def _candidate_context(
    ref: str, candidate: GroundedContactCandidate
) -> dict[str, object]:
    contact = candidate.contact
    return {
        "ref": ref,
        "job_title": contact.job_title,
        "matched_target_role_ref": candidate.matched_target_role_ref,
        "discovery_reason": _CONTACT_DETAILS.sub(
            "[contact detail]", contact.discovery_reason or ""
        ),
        "evidence_excerpt": _CONTACT_DETAILS.sub(
            "[contact detail]", candidate.evidence_excerpt
        ),
        "source_url": contact.source_urls[0].url,
        "has_business_email": bool(contact.email),
        "has_linkedin_profile": bool(contact.linkedin_url),
    }


async def select_ranked_contacts(
    eligible: list[GroundedContactCandidate],
    context: dict[str, object],
    *,
    provider: LLMProvider,
    max_contacts: int,
    summary_callback: Callable[[ContactRankingSummary], None] | None = None,
) -> list[ContactCreate]:
    """Apply a complete model ordering or retain the incoming fallback order."""
    started = perf_counter()
    observability = get_observability()
    candidates = {f"c{index}": item for index, item in enumerate(eligible, start=1)}
    refs = list(candidates)
    ranked: list[RankedContactEntry] = []
    skip_reason = None
    fallback_category = None
    validation_outcome = "not_validated"
    metadata = {
        "prompt_name": CONTACT_RANKING_PROMPT.name,
        "prompt_version": CONTACT_RANKING_PROMPT.version,
        "provider": getattr(provider, "provider", None),
        "model": getattr(provider, "model", None),
        "reasoning_effort": getattr(provider, "reasoning_effort", None)
        or "provider_default",
    }
    executed = len(candidates) > 1
    with observability.context(**metadata):
        if len(candidates) < 2:
            skip_reason = (
                "no_eligible_contacts" if not candidates else "single_eligible_contact"
            )
        else:
            user_prompt = json.dumps(
                {
                    **context,
                    "candidates": [
                        _candidate_context(ref, item)
                        for ref, item in candidates.items()
                    ],
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            try:
                async with asyncio.timeout(_RANKING_TIMEOUT_SECONDS):
                    response = await provider.generate_structured(
                        system_prompt=contact_ranking_system_prompt(),
                        user_prompt=user_prompt,
                        response_model=ContactRanking,
                    )
                raw = (
                    response.model_dump()
                    if isinstance(response, BaseModel)
                    else response
                )
                order = ContactRanking.model_validate(raw).ranked_contacts
            except TimeoutError:
                fallback_category = "timeout"
            except (
                ValidationError,
                json.JSONDecodeError,
                LLMResponseError,
            ):
                fallback_category = "structured_output"
                validation_outcome = "invalid"
            except LLMConfigurationError:
                raise
            except LLMError:
                fallback_category = "provider_failure"
            else:
                ordered_refs = [item.contact_ref for item in order]
                if (
                    len(ordered_refs) == len(candidates)
                    and set(ordered_refs) == candidates.keys()
                ):
                    refs, ranked = ordered_refs, order
                    validation_outcome = "valid"
                else:
                    fallback_category = "invalid_permutation"
                    validation_outcome = "invalid"

        selected = [candidates[ref].contact for ref in refs[:max_contacts]]
        summary = ContactRankingSummary(
            eligible_candidate_count=len(candidates),
            executed=executed,
            provider=metadata["provider"],
            model=metadata["model"],
            skip_reason=skip_reason,
            validation_outcome=validation_outcome,
            fallback_used=fallback_category is not None,
            fallback_category=fallback_category,
            selected_contact_count=len(selected),
            duration_ms=int((perf_counter() - started) * 1000),
        )
        observability.event(
            "engagement_contact_ranking_completed",
            operation_name=CONTACT_RANKING_PROMPT.name,
            provider=summary.provider,
            model=summary.model,
            eligible_candidate_count=summary.eligible_candidate_count,
            ranking_executed=summary.executed,
            skip_reason=summary.skip_reason,
            validation_outcome=summary.validation_outcome,
            fallback_used=summary.fallback_used,
            fallback_category=summary.fallback_category,
            selected_contact_count=summary.selected_contact_count,
            ordered_contact_refs=refs,
            duration_ms=summary.duration_ms,
        )
        if summary_callback is not None:
            summary_callback(summary)
        if ranked and observability.capture_io:
            reasons = {entry.contact_ref: entry.reason for entry in ranked}
            # Reasons are opt-in diagnostic text. Strip echoed identity and channel details.
            names = {item.contact.full_name for item in eligible}
            name_pattern = re.compile(
                "|".join(
                    re.escape(name)
                    for name in sorted(names, key=lambda name: (-len(name), name))
                ),
                re.IGNORECASE,
            )
            with observability.span(
                "engagement.contact_ranking_reasons",
                ranking_reasons=json.dumps(
                    {
                        ref: name_pattern.sub(
                            "[contact]",
                            _CONTACT_DETAILS.sub("[contact detail]", reason),
                        )
                        for ref, reason in reasons.items()
                    },
                    ensure_ascii=False,
                ),
            ):
                pass
    return selected
