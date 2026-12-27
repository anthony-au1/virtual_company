"""Bounded opt-in trace metadata for Contact Discovery."""

import asyncio
import json
import re
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from html import unescape
from unicodedata import normalize
from urllib.parse import unquote, urlsplit

from virtual_company.observability import Observability
from virtual_company.services.engagement_contact_matching import (
    GroundedContactCandidate,
    GroundingDiagnostic,
    compact,
    public_source_url,
    source_url_key,
)
from virtual_company.tools.web_search import SearchResult
from virtual_company.utils.url_normalization import sanitize_observability_url
from virtual_company.workflows.engagement.schemas import ContactFinding

_MAX_RETURNED_RESULTS = 12
_MAX_REDACTION_INPUT = 4096
_LINKEDIN_PROFILE = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:[\w-]+\.)*linkedin\.com\.?/(?:in|pub|profile)"
    r"(?=$|[\s<>\"'/;?#])(?:[/;?#][^\s<>\"']*)?",
    re.IGNORECASE,
)
_URL = re.compile(
    r"(?:https?://|(?<![\w@.])(?:[\w-]+\.)+[a-z]{2,}(?=[/?#]))[^\s<>\"']+",
    re.IGNORECASE,
)
_SECRET_LABEL = r"(?:api[_ -]?key|(?:access[_ -]?)?token|secret|password|signature)"
_SENSITIVE_PATH = re.compile(rf"/{_SECRET_LABEL}/", re.IGNORECASE)
_EMAIL_LOCAL_CHARS = r"\w.!#$%&'*+/=?^`{|}~-"
_EMAIL_ADDRESS = rf"(?<![{_EMAIL_LOCAL_CHARS}])[{_EMAIL_LOCAL_CHARS}]+@[\w.-]+"
_EMAIL = re.compile(_EMAIL_ADDRESS)
_SENSITIVE_TEXT = re.compile(
    rf"(?:mailto:)?{_EMAIL_ADDRESS}"
    r"|(?:tel:)?(?<!\w)\+?\d(?:[(). -]*\d){6,}(?!\w)"
    r"|\bbearer\s+[\w./+=~-]+"
    rf"|\b{_SECRET_LABEL}\b[\"']?\s*[=:]\s*(?:\"[^\"]*\"|'[^']*'|[^\s&;,<>]+)",
    re.IGNORECASE,
)


def trace_url(value: str) -> str:
    """Keep a public locator after removing credentials and sensitive paths."""
    if len(value) > _MAX_REDACTION_INPUT:
        return "[redacted]"
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return "[redacted]"
        _ = parsed.port
        # Check decoded path data before the generic URL sanitizer truncates it.
        path = normalize("NFKC", unquote(parsed.path))
        if _LINKEDIN_PROFILE.match(f"{parsed.hostname.rstrip('.')}{path}"):
            return "[LinkedIn profile]"
        if (
            _SENSITIVE_TEXT.search(path)
            or _SENSITIVE_PATH.search(path)
            or _LINKEDIN_PROFILE.search(path)
            or any(char in "@;?#" or not char.isprintable() for char in path)
        ):
            return sanitize_observability_url(parsed._replace(path="").geturl())
        return sanitize_observability_url(value)
    except ValueError:
        return "[redacted]"


def _redact_text_urls(preview: str) -> str:
    preview = _LINKEDIN_PROFILE.sub("[LinkedIn profile]", preview)
    return _URL.sub(
        lambda match: trace_url(
            match[0] if "://" in match[0] else f"https://{match[0]}"
        ),
        preview,
    )


def trace_text(value: str, max_chars: int) -> str:
    """Redact contact and credential patterns before taking the text preview."""
    preview = _redact_text_urls(unescape(value[:_MAX_REDACTION_INPUT]))
    preview = _redact_text_urls(normalize("NFKC", unquote(preview)))
    preview = _SENSITIVE_TEXT.sub("[redacted]", preview)
    return compact("".join(char if char.isprintable() else " " for char in preview))[
        :max_chars
    ]


@dataclass
class SearchDiagnostic:
    priority: int
    query: str
    outcome: str = "failed"
    returned_count: int = 0
    results: list[SearchResult] = field(default_factory=list)
    all_url_keys: set[str] = field(default_factory=set)

    def record_results(self, results: list[SearchResult]) -> None:
        self.outcome = "completed"
        self.returned_count = len(results)
        self.results = results[:_MAX_RETURNED_RESULTS]
        self.all_url_keys = {
            source_url_key(url)
            for result in results
            if (url := public_source_url(result.url)) is not None
        }

    def emit(
        self,
        observability: Observability,
        *,
        result_limit: int,
        selected: dict[str, tuple[int, int, int]],
        selection_completed: bool,
        seen_urls: set[str],
    ) -> None:
        rows = []
        prior_seen = set(seen_urls)
        local_seen: set[str] = set()
        for rank, result in enumerate(self.results, start=1):
            source_index = None
            url = public_source_url(result.url) if rank <= result_limit else None
            if rank > result_limit:
                disposition = "query_result_limit"
            elif url is None:
                disposition = "invalid_url"
            elif selection := selected.get(source_url_key(url)):
                priority, selected_rank, source_index = selection
                disposition = (
                    "selected"
                    if (priority, selected_rank) == (self.priority, rank)
                    else "duplicate"
                )
            else:
                key = source_url_key(url)
                if key in prior_seen or key in local_seen:
                    disposition = "duplicate"
                else:
                    disposition = (
                        "source_limit"
                        if selection_completed
                        else "selection_not_reached"
                    )
            if url is not None:
                local_seen.add(source_url_key(url))
            rows.append(
                {
                    "rank": rank,
                    "url": trace_url(result.url),
                    "title": trace_text(result.title, 160),
                    "snippet": trace_text(result.snippet, 320)
                    if result.snippet
                    else None,
                    "disposition": disposition,
                    "source_index": source_index,
                }
            )
        with observability.span(
            "engagement.contact_search_query",
            contact_query_priority=self.priority,
            query=trace_text(self.query, 500),
            search_outcome=self.outcome,
            returned_count=self.returned_count,
            omitted_result_count=self.returned_count - len(rows),
            results_json=json.dumps(rows, ensure_ascii=False),
        ):
            pass
        seen_urls.update(self.all_url_keys)


def _channel_outcome(
    supplied: str | None, attributed: str | None, grounded: bool
) -> str:
    if attributed:
        return "attributed"
    if not supplied or not supplied.strip():
        return "absent"
    return "not_attributed" if grounded else "not_evaluated"


@dataclass
class SourceDiagnostic:
    fetch_outcome: str = "in_progress"
    final_url: str | None = None
    http_status: int | None = None
    error_type: str | None = None
    processing_outcome: str = "not_attempted"
    source_rejection_reason: str | None = None
    content_truncated: bool | None = None
    fetched_content_chars: int | None = None
    extraction_input_chars: int | None = None
    input_email_present: bool | None = None
    input_linkedin_profile_present: bool | None = None
    extracted_count: int = 0
    accepted_count: int = 0
    rejected_count: int = 0
    email_outcomes: Counter[str] = field(default_factory=Counter)
    linkedin_outcomes: Counter[str] = field(default_factory=Counter)
    rejection_reasons: Counter[str] = field(default_factory=Counter)
    matched_target_roles: Counter[str] = field(default_factory=Counter)
    grounding_checks: list[dict[str, object]] = field(default_factory=list)

    def record_extraction_input(
        self, content: str, source_url: str, page_title: str | None
    ) -> None:
        # Callers pass the same bounded body window that extraction receives.
        preview = normalize(
            "NFKC",
            unquote(
                unescape(f"{source_url[:500]}\n{(page_title or '')[:500]}\n{content}")
            ),
        )
        self.input_email_present = bool(_EMAIL.search(preview))
        self.input_linkedin_profile_present = bool(_LINKEDIN_PROFILE.search(preview))

    def record_contact(
        self,
        finding: ContactFinding,
        candidate: GroundedContactCandidate | None,
        rejection_reason: str | None,
        grounding: GroundingDiagnostic | None = None,
    ) -> None:
        contact = candidate.contact if candidate else None
        self.accepted_count += int(contact is not None)
        self.rejected_count += int(contact is None)
        if rejection_reason:
            self.rejection_reasons[rejection_reason] += 1
        role_ref = finding.matched_target_role_ref or "unmatched"
        self.matched_target_roles[trace_text(role_ref, 100)] += 1
        if grounding is not None or rejection_reason:
            self.grounding_checks.append(
                {
                    "target_role_ref": trace_text(role_ref, 100),
                    "reason_code": (
                        grounding.reason_code
                        if grounding is not None
                        else rejection_reason
                    ),
                }
            )
        self.email_outcomes[
            _channel_outcome(
                finding.email, contact.email if contact else None, contact is not None
            )
        ] += 1
        self.linkedin_outcomes[
            _channel_outcome(
                finding.linkedin_url,
                contact.linkedin_url if contact else None,
                contact is not None,
            )
        ] += 1


@contextmanager
def observe_source(
    observability: Observability, source_index: int, url: str
) -> Iterator[SourceDiagnostic | None]:
    if not observability.capture_io:
        yield None
        return
    diagnostic = SourceDiagnostic()
    try:
        yield diagnostic
    except (Exception, asyncio.CancelledError) as error:
        outcome = "cancelled" if isinstance(error, asyncio.CancelledError) else "failed"
        diagnostic.error_type = type(error).__name__
        if diagnostic.fetch_outcome == "in_progress":
            diagnostic.fetch_outcome = outcome
        else:
            diagnostic.processing_outcome += f"_{outcome}"
        raise
    finally:
        with observability.span(
            "engagement.contact_discovery_source",
            source_index=source_index,
            source_url=trace_url(url),
            final_url=trace_url(diagnostic.final_url) if diagnostic.final_url else None,
            fetch_outcome=diagnostic.fetch_outcome,
            http_status=diagnostic.http_status,
            error_type=diagnostic.error_type,
            processing_outcome=diagnostic.processing_outcome,
            source_rejection_reason=diagnostic.source_rejection_reason,
            content_truncated=diagnostic.content_truncated,
            fetched_content_chars=diagnostic.fetched_content_chars,
            extraction_input_chars=diagnostic.extraction_input_chars,
            input_email_present=diagnostic.input_email_present,
            input_linkedin_profile_present=diagnostic.input_linkedin_profile_present,
            extracted_count=diagnostic.extracted_count,
            accepted_count=diagnostic.accepted_count,
            rejected_count=diagnostic.rejected_count,
            email_outcomes=json.dumps(diagnostic.email_outcomes),
            linkedin_outcomes=json.dumps(diagnostic.linkedin_outcomes),
            rejection_reasons=json.dumps(diagnostic.rejection_reasons),
            matched_target_roles=json.dumps(diagnostic.matched_target_roles),
            grounding_checks=json.dumps(diagnostic.grounding_checks),
        ):
            pass
