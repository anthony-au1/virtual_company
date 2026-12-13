"""Shared Contact Discovery eligibility validation for Strategy target roles."""

from pydantic import TypeAdapter, ValidationError

from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import TargetRoleInput

_ROLE = TypeAdapter(TargetRoleInput)


def require_usable_target_roles(value: object) -> list[TargetRoleInput]:
    """Return normalized nonblank roles or raise a business eligibility error."""
    if value is None:
        raise ContactDiscoveryTargetRolesRequiredError
    if not isinstance(value, list):
        raise EngagementValidationError("Invalid Contact Discovery target roles")

    roles: list[TargetRoleInput] = []
    try:
        for item in value:
            if isinstance(item, dict) and not str(item.get("role", "")).strip():
                continue
            roles.append(_ROLE.validate_python(item))
    except ValidationError:
        raise EngagementValidationError(
            "Invalid Contact Discovery target roles"
        ) from None

    if not roles:
        raise ContactDiscoveryTargetRolesRequiredError
    return sorted(roles, key=lambda role: role.priority)
