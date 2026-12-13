"""Contact Discovery eligibility and conservative title comparisons."""

import re
from unicodedata import normalize

from pydantic import TypeAdapter, ValidationError

from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import TargetRoleInput

_ROLE = TypeAdapter(TargetRoleInput)
_WORDS = re.compile(r"[^\W_]+[+#]*")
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
_GEOGRAPHY = {"apac", "emea", "latam", "anz", "dach", "asean", "uk", "us", "usa", "eu"}
_SCOPE = _GEOGRAPHY | {"regional", "global"}


def _title_parts(title: str) -> tuple[tuple[str, ...], frozenset[str]]:
    text = normalize("NFC", title).casefold().strip()
    expanded, _, abbreviation = text.rpartition("(")
    if text.endswith(")") and _TITLE_ABBREVIATIONS.get(abbreviation[:-1]) == expanded.strip():
        text = expanded.strip()
    words = _WORDS.findall(text)
    start, stop = 0, len(words)
    scope = set()
    while start < stop and words[start] in _SCOPE:
        scope.add(words[start])
        start += 1
    while start < stop and words[stop - 1] in _SCOPE:
        stop -= 1
        scope.add(words[stop])
    if scope & _GEOGRAPHY:
        scope.discard("regional")

    core = " ".join(_TITLE_ABBREVIATIONS.get(word, word) for word in words[start:stop])
    core = re.sub(r"^((?:(?:senior|executive) )?vice president) of ", r"\1 ", core)
    return tuple(core.split()), frozenset(scope)


def matches_target_role(title: str, target: str) -> bool:
    observed, observed_scope = _title_parts(title)
    expected, expected_scope = _title_parts(target)
    # A generic role can include a single regional or global qualifier.
    scoped_match = (
        observed_scope == expected_scope if expected_scope else len(observed_scope) <= 1
    )
    return bool(observed) and observed == expected and scoped_match


def require_usable_target_roles(value: object) -> list[TargetRoleInput]:
    """Return roles with a usable title or raise a business eligibility error."""
    if value is None:
        raise ContactDiscoveryTargetRolesRequiredError
    if not isinstance(value, list):
        raise EngagementValidationError("Invalid Contact Discovery target roles")

    roles: list[TargetRoleInput] = []
    try:
        for item in value:
            if isinstance(item, dict):
                label = item.get("role", "")
                if isinstance(label, str) and not _WORDS.search(label):
                    continue
            role = _ROLE.validate_python(item)
            if _title_parts(role.role)[0]:
                roles.append(role)
    except ValidationError:
        raise EngagementValidationError(
            "Invalid Contact Discovery target roles"
        ) from None

    if not roles:
        raise ContactDiscoveryTargetRolesRequiredError
    return sorted(roles, key=lambda role: role.priority)
