"""Contact Discovery Target Role eligibility checks."""

from pydantic import TypeAdapter, ValidationError

from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import TargetRoleInput

_ROLES = TypeAdapter(list[TargetRoleInput])


def require_usable_target_roles(value: object) -> list[TargetRoleInput]:
    """Validate the supplied roles and order them by their configured priority."""
    if value is None:
        raise ContactDiscoveryTargetRolesRequiredError
    if not isinstance(value, list):
        raise EngagementValidationError("Invalid Contact Discovery target roles")
    try:
        roles = _ROLES.validate_python(value)
    except ValidationError:
        raise EngagementValidationError(
            "Invalid Contact Discovery target roles"
        ) from None
    if not roles:
        raise ContactDiscoveryTargetRolesRequiredError
    priorities = [role.priority for role in roles]
    if len(priorities) != len(set(priorities)):
        raise EngagementValidationError("Invalid Contact Discovery target roles")
    return sorted(roles, key=lambda role: role.priority)
