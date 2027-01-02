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

_LINKEDIN_PROFILE = re.compile(r"/in/([a-z0-9][a-z0-9%-]*)/?", re.IGNORECASE)
_EMAIL = re.compile(r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*@([a-z0-9.-]+)", re.IGNORECASE)
_RESTRICTED_ACCESS_PATHS = {
    "login", "log-in", "log_in", "signin", "sign-in", "sign_in",
    "authwall", "auth-wall", "auth_wall", "signup", "sign-up", "sign_up", "register",
}
_PRIVATE_QUERY_KEYS = {"token", "access_token", "auth", "signature", "x-amz-signature"}
_RECORD_START = r"(?:^|(?<=[.!?] )|(?<=\n))"
_RECORD_END = r"(?=$|\n|[.!?](?:\s|$))"
_SENTENCE_BREAK = re.compile(r"[.!?。！？]\s")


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
        # A cut in the input window may leave an incomplete channel value.
        end = r"(?=\n|[.!?]\s)" if self.truncated else _RECORD_END
        return re.finditer(
            rf"{_RECORD_START}(?:{pattern}){end}", self.text, re.IGNORECASE
        )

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


def _literal_text(value: str, *, separator: str) -> str:
    words = separator.join(map(re.escape, value.split()))
    return rf"(?<!\w){words}(?!\w)"


def _grounding_rejection_reason(
    evidence: _Evidence, anchors: tuple[str, str]
) -> str | None:
    """Check the literal excerpt and local name/title anchors."""
    excerpt = _literal_text(evidence.excerpt, separator=r"\s+")
    occurrences = list(re.finditer(excerpt, evidence.text))
    if not occurrences:
        return "literal_excerpt_mismatch"

    anchor_patterns = [
        re.compile(_literal_text(anchor, separator=r"[ \n]"), re.IGNORECASE)
        for anchor in anchors
    ]
    fields = [_literal_text(value, separator=r"[ \n]") for value in anchors]
    pattern = re.compile("|".join(f"({field})" for field in fields), re.IGNORECASE)
    anchor_present = [False] * len(anchors)
    for occurrence in occurrences:
        passage = occurrence[0]
        for index, anchor_pattern in enumerate(anchor_patterns):
            anchor_present[index] |= bool(anchor_pattern.search(passage))
        if evidence.truncated and occurrence.end() == len(evidence.text):
            continue
        # Use the fetched layout even when the model flattens line breaks.
        seen: set[int | None] = set()
        end = 0
        for match in pattern.finditer(passage):
            gap = passage[end : match.start()]
            before_break, _, after_break = gap.partition("\n")
            # Do not link across sentences, skipped lines, or populated lines on both sides.
            if (
                _SENTENCE_BREAK.search(gap)
                or "\n" in after_break
                or (before_break.strip() and after_break.strip())
            ):
                seen.clear()
            seen.add(match.lastindex)
            if len(seen) == len(anchors):
                return None
            end = match.end()
    if not anchor_present[0]:
        return "missing_name_anchor"
    if not anchor_present[1]:
        return "missing_job_title_anchor"
    return "local_anchor_proximity_failed"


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


@dataclass
class GroundingDiagnostic:
    """Opt-in, content-free explanation of the deterministic grounding decision."""

    reason_code: str | None = None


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
    diagnostics: GroundingDiagnostic | None = None,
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
        normalize("NFC", compact(value)) for value in (name, title, company_name)
    )
    first_party = _matches_domain(urlsplit(source_url).hostname, domain)
    anchors = (comparison_name, comparison_title)
    fields_valid = all(
        value and "\x00" not in value
        for value in (*anchors, excerpt, comparison_company)
    )
    if not fields_valid:
        if diagnostics is not None:
            diagnostics.reason_code = "invalid_required_fields"
        return None

    rejection_reason = _grounding_rejection_reason(evidence, anchors)
    if diagnostics is not None:
        diagnostics.reason_code = rejection_reason or "accepted"
    if rejection_reason:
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
            not first_party,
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
        groups, lambda grp: (finding.source_key for finding in grp.findings)
    )
    disputed_emails: set[str] = set()
    groups = _merge_compatible(
        groups, lambda grp: grp.emails, disputed_emails=disputed_emails
    )
    groups = _merge_compatible(
        groups,
        lambda grp: ((grp.findings[0].contact.company_name, name) for name in grp.names),
        require_compatible_emails=True,
    )
    groups.sort(key=lambda grp: _finding_order(grp.findings[0]))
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
            finding.contact.discovery_reason or "",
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
    require_compatible_emails: bool = False,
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
        companies = {item.contact.company_name for item in combined.findings}
        if len(companies) == 1 and len(combined.names) == 1 and len(combined.profiles) <= 1:
            if require_compatible_emails:
                # Name alone cannot resolve disjoint grounded addresses.
                known_emails = [emails for group in members if (emails := group.emails)]
                if known_emails and not set.intersection(*known_emails):
                    result.extend(members)
                    continue
            result.append(combined)
        else:
            result.extend(members)
            if disputed_emails is not None:
                counts = Counter(email for group in members for email in group.emails)
                disputed_emails.update(email for email, count in counts.items() if count > 1)
    return result
