"""Ground Contact Discovery findings in fetched text and rank them."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from virtual_company.domain.engagement.contracts import VerificationStatus
from virtual_company.domain.engagement.dtos import (
    ContactCreate,
    ContactSourceInput,
    TargetRoleInput,
)
from virtual_company.utils.url_normalization import normalize_fetch_url
from virtual_company.workflows.engagement.schemas import ContactFinding

_WORDS = re.compile(r"[^\W_]+")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_FORMER = re.compile(
    r"\b(?:former(?:ly)?|previously|retired|ex[- ]|served as|no longer)\b",
    re.IGNORECASE,
)
_ASSISTANT = re.compile(r"\b(?:assistant|secretary) (?:to|for)\b", re.IGNORECASE)
_LINKEDIN_PROFILE = re.compile(r"/in/([a-z0-9][a-z0-9%-]*)/?", re.IGNORECASE)
_EMAIL = re.compile(r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*@([a-z0-9.-]+)", re.IGNORECASE)
_PUBLIC_ACCESS_PATHS = {"login", "signin", "authwall", "signup", "register"}
_PRIVATE_QUERY_KEYS = {"token", "access_token", "auth", "signature", "x-amz-signature"}
_TITLE_ABBREVIATIONS = {
    "ceo": "chief executive officer",
    "cfo": "chief financial officer",
    "cio": "chief information officer",
    "ciso": "chief information security officer",
    "coo": "chief operating officer",
    "cto": "chief technology officer",
    "vp": "vice president",
    "svp": "senior vice president",
}


def compact(value: str) -> str:
    return " ".join(value.split())


def public_source_url(value: str) -> str | None:
    try:
        url = urlsplit(value.strip())
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or _PUBLIC_ACCESS_PATHS.intersection(url.path.casefold().split("/"))
            or any(
                key.casefold() in _PRIVATE_QUERY_KEYS for key, _ in parse_qsl(url.query)
            )
        ):
            return None
        return normalize_fetch_url(value)
    except ValueError:
        return None


def _matches_domain(host: str | None, domain: str | None) -> bool:
    return bool(host and domain and (host == domain or host.endswith(f".{domain}")))


def _mentions(text: str, value: str) -> bool:
    return bool(value) and bool(
        re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text, re.IGNORECASE)
    )


def _title_text(title: str) -> str:
    return " ".join(
        _TITLE_ABBREVIATIONS.get(word, word)
        for word in _WORDS.findall(title.casefold())
    )


def _profile_url(value: str | None, *, excerpt: str, source_url: str) -> str | None:
    if not value or not (
        re.search(rf"(?<!\w){re.escape(value)}(?![\w%/?#-])", excerpt)
        or public_source_url(value) == source_url
    ):
        return None
    url = urlsplit(public_source_url(value) or "")
    match = _LINKEDIN_PROFILE.fullmatch(url.path)
    if not _matches_domain(url.hostname, "linkedin.com") or match is None:
        return None
    slug = unquote(match[1]).casefold()
    if not slug.replace("-", "").isalnum():
        return None
    return f"https://www.linkedin.com/in/{quote(slug)}"


def _business_email(
    value: str | None, *, excerpt: str, domain: str | None
) -> str | None:
    if value is None:
        return None
    value = value.strip()
    match = _EMAIL.fullmatch(value)
    if (
        match is None
        or not _matches_domain(match[1].lower(), domain)
        or not re.search(
            rf"(?<![\w.+@%-]){re.escape(value)}(?![\w@%-]|\.[\w])", excerpt
        )
    ):
        return None
    local_part, _, host = value.rpartition("@")
    return f"{local_part}@{host.lower()}"


@dataclass(frozen=True)
class RankedContact:
    contact: ContactCreate
    rank: tuple[int, bool, int, str, str, str]
    source_key: tuple[str, str, str, str]


def ground_contact(
    finding: ContactFinding,
    *,
    company_name: str,
    domain: str | None,
    roles: list[TargetRoleInput],
    source_url: str,
    content: str,
    page_title: str | None = None,
) -> RankedContact | None:
    name, title, excerpt = map(
        compact, (finding.full_name, finding.job_title, finding.excerpt)
    )
    if (
        not excerpt
        or excerpt not in content
        or not _mentions(excerpt, name)
        or not _mentions(excerpt, title)
        or not _mentions(excerpt, company_name)
        or _FORMER.search(excerpt)
        or _ASSISTANT.search(title)
    ):
        return None
    normalized_title = _title_text(title)
    role = min(
        (role for role in roles if _mentions(normalized_title, _title_text(role.role))),
        key=lambda role: role.priority,
        default=None,
    )
    if role is None:
        return None

    current_year = datetime.now(UTC).year

    def latest_year(text: str) -> int:
        return max(
            (int(value) for value in _YEAR.findall(text) if int(value) <= current_year),
            default=0,
        )

    excerpt_year, page_year = latest_year(excerpt), latest_year(page_title or "")
    if any(year and year < current_year - 2 for year in (excerpt_year, page_year)):
        return None

    contact = ContactCreate(
        full_name=name,
        job_title=title,
        company_name=company_name,
        email=_business_email(finding.email, excerpt=excerpt, domain=domain),
        linkedin_url=_profile_url(
            finding.linkedin_url, excerpt=excerpt, source_url=source_url
        ),
        discovery_reason=f"Public source lists a role matching the Strategy target: {role.role}.",
        source_urls=[
            ContactSourceInput(
                url=source_url,
                description=f"Page lists {name} as {title} at {company_name}.",
            )
        ],
        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
    )
    return RankedContact(
        contact=contact,
        rank=(
            role.priority,
            not _matches_domain(urlsplit(source_url).hostname, domain),
            -max(excerpt_year, page_year),
            name.casefold(),
            title.casefold(),
            source_url,
        ),
        source_key=(source_url, name.casefold(), title.casefold(), excerpt),
    )


def rank_and_deduplicate(
    findings: list[RankedContact], limit: int
) -> list[ContactCreate]:
    groups: list[tuple[set[tuple[str, ...]], ContactCreate]] = []
    for finding in sorted(findings, key=lambda item: (item.rank, item.source_key)):
        contact = finding.contact.model_copy(deep=True)
        keys = {("source", *finding.source_key)}
        if contact.linkedin_url:
            keys.add(("profile", contact.linkedin_url))
        if contact.email:
            keys.add(("email", contact.email.casefold(), contact.full_name.casefold()))
        matches = [
            (group_keys, item) for group_keys, item in groups if keys & group_keys
        ]
        if not matches:
            groups.append((keys, contact))
            continue
        first_keys, first = matches[0]
        first_keys.update(keys)
        for other_keys, other in matches[1:]:
            first_keys.update(other_keys)
            _merge_sources(first, other)
            groups.remove((other_keys, other))
        _merge_sources(first, contact)
    return [contact for _, contact in groups[:limit]]


def _merge_sources(preferred: ContactCreate, other: ContactCreate) -> None:
    existing_urls = {source.url for source in preferred.source_urls}
    preferred.source_urls.extend(
        source for source in other.source_urls if source.url not in existing_urls
    )
    preferred.linkedin_url = preferred.linkedin_url or other.linkedin_url
    preferred.email = preferred.email or other.email
