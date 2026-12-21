"""Ground and deduplicate Contact Discovery findings."""

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, replace
from unicodedata import normalize
from urllib.parse import quote, unquote, unquote_plus, urlsplit

from virtual_company.domain.engagement.contracts import VerificationStatus
from virtual_company.domain.engagement.dtos import (
    ContactCreate,
    ContactSourceInput,
    TargetRoleInput,
)
from virtual_company.utils.url_normalization import is_tracking_query_parameter
from virtual_company.workflows.engagement.schemas import ContactFinding

_TENURE_YEAR = r"(?:19|20)\d{2}"
_LINKEDIN_PROFILE = re.compile(r"/in/([a-z0-9][a-z0-9%-]*)/?", re.IGNORECASE)
_EMAIL = re.compile(r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*@([a-z0-9.-]+)", re.IGNORECASE)
_RESTRICTED_ACCESS_PATHS = {
    "login", "log-in", "log_in", "signin", "sign-in", "sign_in",
    "authwall", "auth-wall", "auth_wall", "signup", "sign-up", "sign_up", "register",
}
_PRIVATE_QUERY_KEYS = {"token", "access_token", "auth", "signature", "x-amz-signature"}
_RECORD_START = r"(?:^|(?<=[.!?] )|(?<=\n))"
_RECORD_END = r"(?=$|\n|[.!?](?:\s|$))"
_NONCURRENT_TITLE = re.compile(
    r"^(?:the |an? )?(?:(?:former|formerly|previously|retired|not|never|no longer)\s|ex-)",
    re.IGNORECASE,
)


def compact(value: str) -> str:
    return " ".join(value.split())


def public_source_url(value: str) -> str | None:
    """Validate an evidence URL without rewriting the fetched locator."""
    value = value.strip()
    try:
        url = urlsplit(value)
        _ = url.port  # Validate the authority, including bracketed IPv6 with a port.
        path_segments = unquote(url.path).casefold().split("/")
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or any(char.isspace() or ord(char) < 32 for char in value)
            or any(
                segment.split(";", 1)[0] in _RESTRICTED_ACCESS_PATHS
                for segment in path_segments
            )
            or any(
                _query_key(part).casefold() in _PRIVATE_QUERY_KEYS
                for part in url.query.split("&")
            )
        ):
            return None
        return value
    except ValueError:
        return None


def _query_key(parameter: str) -> str:
    return unquote_plus(parameter.partition("=")[0])


def source_url_key(url: str) -> str:
    """Ignore fragments and known tracking keys without re-encoding the query."""
    base, separator, query = url.partition("#")[0].partition("?")
    kept = [
        part for part in query.split("&")
        if not is_tracking_query_parameter(_query_key(part))
    ]
    return f"{base}{separator}{'&'.join(kept)}" if kept else base


def _matches_domain(host: str | None, domain: str | None) -> bool:
    host = (host or "").lower().removesuffix(".")
    domain = (domain or "").lower().removesuffix(".")
    return bool(domain and (host == domain or host.endswith(f".{domain}")))


def _canonical_profile(value: str) -> str | None:
    url = urlsplit(public_source_url(value) or "")
    match = _LINKEDIN_PROFILE.fullmatch(url.path)
    default_port = 443 if url.scheme == "https" else 80
    if (
        not _matches_domain(url.hostname, "linkedin.com")
        or url.port not in {None, default_port}
        or match is None
    ):
        return None
    slug = unquote(match[1]).casefold()
    if not slug.replace("-", "").isalnum():
        return None
    return f"https://www.linkedin.com/in/{quote(slug)}"


def _business_email(value: str, domain: str | None) -> str | None:
    match = _EMAIL.fullmatch(value)
    if match is None or not _matches_domain(match[1].lower(), domain):
        return None
    local_part, _, host = value.rpartition("@")
    return f"{local_part}@{host.lower().removesuffix('.')}"


@dataclass(frozen=True)
class _Evidence:
    excerpt: str
    text: str
    truncated: bool

    def records(self, pattern: str) -> Iterable[re.Match[str]]:
        # A cut in the input window is not evidence of a completed company name.
        end = r"(?=\n|[.!?]\s)" if self.truncated else _RECORD_END
        return re.finditer(
            rf"{_RECORD_START}(?:{pattern}){end}", self.text, re.IGNORECASE
        )

    def supports(self, pattern: str) -> bool:
        return any(claim[0] in self.excerpt for claim in self.records(pattern))

    def detail_records(self, label: str) -> Iterable[re.Match[str]]:
        return self.records(
            rf"(?P<owner>[^.!?\n]{{1,255}}?)(?:['’]s| [—–-]) {label}: "
            r"(?P<value>\S+?)"
        )


def _person_key(name: str) -> str:
    return normalize("NFC", compact(name).casefold())


def _owns_detail(
    records: Iterable[re.Match[str]], name: str, excerpt: str | None = None
) -> bool:
    owner = _person_key(name)
    found = False
    for record in records:
        if _person_key(record["owner"]) != owner:
            return False
        found |= excerpt is None or record[0] in excerpt
    return found


def _supports_employment(
    evidence: _Evidence, name: str, title: str, company_name: str
) -> bool:
    # A qualifier embedded in the extracted title cannot establish current work.
    if _NONCURRENT_TITLE.match(title):
        return False
    person, job, company = map(re.escape, (name, title, company_name))
    affiliation = rf"(?:at|of|for) {company}"
    role_at_company = rf"(?:the )?{job} {affiliation}"
    negated = (
        rf"{person} (?:(?:is|was) (?:not|never|no longer|formerly|previously)"
        rf"|isn['’]t|wasn['’]t) (?:currently )?{role_at_company}"
        rf"|{person}, former {job}(?: until {_TENURE_YEAR})? {affiliation}"
    )
    if any(evidence.records(negated)):
        return False
    present = r"(?:is(?: currently| now)?|(?:currently |now )?serves as)"
    prior_responsibility = (
        r"(?:, (?:previously|formerly) (?:led|headed|worked in)"
        r"(?: (?!and\b|but\b|not\b|no\b|until\b)[\w&/-]+)+)?"
    )
    current_claims = (
        rf"{person} {present} {role_at_company}(?: since {_TENURE_YEAR})?",
        rf"{person} has (?:served as|been) {role_at_company} since {_TENURE_YEAR}",
        rf"{person} joined {company} in {_TENURE_YEAR} and {present} (?:the )?{job}",
        (
            rf"{person} was appointed (?:as )?{role_at_company} in {_TENURE_YEAR}"
            rf" and (?:currently |still |now )?serves as (?:the )?{job}"
        ),
        rf"{person}, (?:{role_at_company}|{job}, {company})",
    )
    return evidence.supports(rf"(?:{'|'.join(current_claims)}){prior_responsibility}")


def _attributed_email(
    value: str, *, evidence: _Evidence, name: str, domain: str | None
) -> str | None:
    email = _business_email(value, domain)
    if email is None:
        return None
    records = (
        record for record in evidence.detail_records(r"(?:(?:business|professional|work) )?email")
        if _business_email(record["value"], domain) == email
    )
    return email if _owns_detail(records, name, evidence.excerpt) else None


def _attributed_profile(
    value: str,
    *,
    evidence: _Evidence,
    name: str,
    title: str,
    company_name: str,
    source_url: str,
    page_title: str,
) -> str | None:
    profile = _canonical_profile(value)
    if profile is None:
        return None
    label = r"(?:LinkedIn(?: profile)?|profile)"
    records = []
    named_profiles = set()
    owner = _person_key(name)
    for record in evidence.detail_records(label):
        canonical = _canonical_profile(record["value"])
        if canonical == profile:
            records.append(record)
        if canonical and _person_key(record["owner"]) == owner and record[0] in evidence.excerpt:
            named_profiles.add(canonical)
    if named_profiles - {profile}:
        return None
    if _owns_detail(records, name, evidence.excerpt):
        return profile
    # A profile's own title can identify the owner. The URL or its slug cannot.
    profile_title = (
        rf"{re.escape(name)}(?: [—–-] {re.escape(title)} at {re.escape(company_name)})?"
        r" \| LinkedIn"
    )
    if (
        (not records or _owns_detail(records, name))
        and profile == _canonical_profile(source_url)
        and re.fullmatch(profile_title, normalize("NFC", compact(page_title)), re.IGNORECASE)
    ):
        return profile
    return None


@dataclass(frozen=True)
class GroundedContactCandidate:
    contact: ContactCreate
    fallback_sort_key: tuple[int, bool, str, str, str]
    source_key: tuple[str, str, str, str]
    matched_target_role_ref: str | None

    @property
    def evidence_excerpt(self) -> str:
        return self.source_key[3]


def ground_contact(
    finding: ContactFinding,
    *,
    company_name: str,
    domain: str | None,
    role: TargetRoleInput,
    source_url: str,
    content: str,
    page_title: str | None = None,
    content_truncated: bool = False,
) -> GroundedContactCandidate | None:
    name, title, excerpt = map(
        compact, (finding.full_name, finding.job_title, finding.excerpt)
    )
    evidence = _Evidence(
        normalize("NFC", excerpt),
        "\n".join(compact(line) for line in normalize("NFC", content).splitlines()),
        content_truncated,
    )
    comparison_name, comparison_title, comparison_company = (
        normalize("NFC", value) for value in (name, title, company_name)
    )
    if (
        not all((name, title, company_name, excerpt))
        or evidence.excerpt not in compact(evidence.text)
        or not _supports_employment(evidence, comparison_name, comparison_title, comparison_company)
    ):
        return None
    contact = ContactCreate(
        full_name=name,
        job_title=title,
        company_name=company_name,
        email=_attributed_email(
            (finding.email or "").strip(), evidence=evidence, name=name, domain=domain
        ),
        linkedin_url=_attributed_profile(
            (finding.linkedin_url or "").strip(),
            evidence=evidence,
            name=comparison_name,
            title=comparison_title,
            company_name=comparison_company,
            source_url=source_url,
            page_title=page_title or "",
        ),
        discovery_reason=compact(finding.reason or ""),
        source_urls=[
            ContactSourceInput(
                url=source_url,
                description=f"Page lists {name} as {title} at {company_name}.",
            )
        ],
        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
    )
    return GroundedContactCandidate(
        contact=contact,
        fallback_sort_key=(
            role.priority,
            not _matches_domain(urlsplit(source_url).hostname, domain),
            comparison_name.casefold(),
            comparison_title.casefold(),
            source_url,
        ),
        source_key=(
            source_url, comparison_name.casefold(), comparison_title.casefold(), evidence.excerpt
        ),
        matched_target_role_ref=finding.matched_target_role_ref,
    )


def deduplicate_contacts(findings: list[GroundedContactCandidate]) -> list[GroundedContactCandidate]:
    """Retain the preferred observation and merged contact in fallback order."""
    groups = [_ContactGroup([finding]) for finding in findings]
    profile_names: defaultdict[str, set[str]] = defaultdict(set)
    for group in groups:
        for profile in group.profiles:
            profile_names[profile].update(group.names)
    disputed_profiles = {
        profile for profile, names in profile_names.items() if len(names) > 1
    }

    groups = _merge_compatible(groups, lambda group: group.profiles - disputed_profiles)
    groups = _merge_compatible(
        groups, lambda group: (finding.source_key for finding in group.findings)
    )
    disputed_emails: set[str] = set()
    groups = _merge_compatible(
        groups, lambda group: group.emails, disputed_emails=disputed_emails
    )
    groups.sort(key=lambda group: _finding_order(group.findings[0]))
    return [group.candidate(disputed_profiles, disputed_emails) for group in groups]


def _finding_order(
    finding: GroundedContactCandidate,
) -> tuple[tuple[int, bool, str, str, str], tuple[str, str, str, str], tuple[str, ...]]:
    return (
        finding.fallback_sort_key,
        finding.source_key,
        (
            finding.contact.full_name,
            finding.contact.job_title or "",
            finding.contact.linkedin_url or "",
            finding.contact.email or "",
        ),
    )


@dataclass(frozen=True)
class _ContactGroup:
    findings: list[GroundedContactCandidate]

    @property
    def names(self) -> set[str]:
        return {_person_key(item.contact.full_name) for item in self.findings}

    @property
    def profiles(self) -> set[str]:
        return {url for item in self.findings if (url := item.contact.linkedin_url)}

    @property
    def emails(self) -> set[str]:
        return {email for item in self.findings if (email := item.contact.email)}

    def candidate(
        self, disputed_profiles: set[str], disputed_emails: set[str]
    ) -> GroundedContactCandidate:
        representative = self.findings[0]
        preferred = representative.contact.model_copy(deep=True)
        sources: dict[str, ContactSourceInput] = {}
        for item in self.findings:
            for source in item.contact.source_urls:
                sources.setdefault(source.url, source)
        emails = self.emails
        preferred.source_urls = list(sources.values())
        preferred.linkedin_url = next(iter(self.profiles - disputed_profiles), None)
        preferred.email = (
            next(iter(emails))
            if len(emails) == 1 and emails.isdisjoint(disputed_emails)
            else None
        )
        return replace(representative, contact=preferred)


def _merge_compatible(
    groups: list[_ContactGroup],
    keys_for: Callable[[_ContactGroup], Iterable[Hashable]],
    *,
    disputed_emails: set[str] | None = None,
) -> list[_ContactGroup]:
    # Resolve all links for this identifier before deciding whether to merge.
    components: list[tuple[set[Hashable], list[_ContactGroup]]] = []
    for group in groups:
        keys, members = set(keys_for(group)), [group]
        matches = [component for component in components if keys & component[0]]
        for other_keys, other_members in matches:
            keys.update(other_keys)
            members.extend(other_members)
            components.remove((other_keys, other_members))
        components.append((keys, members))

    result: list[_ContactGroup] = []
    for _, members in components:
        combined = _ContactGroup(
            sorted((item for group in members for item in group.findings), key=_finding_order)
        )
        if len(combined.names) == 1 and len(combined.profiles) <= 1:
            result.append(combined)
        else:
            result.extend(members)
            if disputed_emails is not None:
                counts = Counter(email for group in members for email in group.emails)
                disputed_emails.update(email for email, count in counts.items() if count > 1)
    return result
