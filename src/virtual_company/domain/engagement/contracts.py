"""Engagement status vocabulary, limits, errors, and pure transition rules."""

from __future__ import annotations

from enum import StrEnum

MIN_ENGAGEMENT_STRATEGIES = 1
DEFAULT_ENGAGEMENT_STRATEGIES = 5
MAX_ENGAGEMENT_STRATEGIES = 10


class EngagementNotFoundError(LookupError):
    """A requested Engagement-owned resource does not exist."""


class EngagementValidationError(ValueError):
    """Engagement input violates an application-level business rule."""


class ContactDiscoveryTargetRolesRequiredError(EngagementValidationError):
    """Contact Discovery cannot start when a Strategy has no usable target roles."""

    code = "CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED"
    message = (
        "Contact discovery is unavailable for this strategy because no target roles "
        "were specified. The strategy remains valid and can still be used for other "
        "purposes."
    )

    def __init__(self) -> None:
        super().__init__(self.message)


class EngagementOwnershipError(EngagementValidationError):
    """A referenced resource is outside the requested Engagement context."""


class EngagementConflictError(ValueError):
    """A protected lifecycle or deletion rule prevents the requested operation."""


class EngagementIntegrityError(RuntimeError):
    """Persisted Engagement relationships violate a required data invariant."""


class EngagementStrategyDispatchError(RuntimeError):
    """Strategy queue publication failed with an explicitly classified outcome."""

    def __init__(self, *, outcome_unknown: bool) -> None:
        self.outcome_unknown = outcome_unknown
        super().__init__(
            "Execution publish outcome is unknown"
            if outcome_unknown
            else "Execution could not be scheduled"
        )


class EngagementRunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class EngagementTargetStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class EngagementStrategyStatus(StrEnum):
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    DISCARDED = "DISCARDED"


class ContactDiscoveryRunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class VerificationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    UNVERIFIED = "UNVERIFIED"


class OutreachMessageType(StrEnum):
    INITIAL = "INITIAL"
    FOLLOW_UP = "FOLLOW_UP"


class OutreachChannel(StrEnum):
    EMAIL = "EMAIL"
    LINKEDIN = "LINKEDIN"


_CONTACT_DISCOVERY_TRANSITIONS: dict[
    ContactDiscoveryRunStatus, frozenset[ContactDiscoveryRunStatus]
] = {
    ContactDiscoveryRunStatus.QUEUED: frozenset(
        {ContactDiscoveryRunStatus.RUNNING, ContactDiscoveryRunStatus.FAILED}
    ),
    ContactDiscoveryRunStatus.RUNNING: frozenset(
        {
            ContactDiscoveryRunStatus.COMPLETED,
            ContactDiscoveryRunStatus.FAILED,
            ContactDiscoveryRunStatus.CANCELLED,
        }
    ),
}


def validate_contact_discovery_transition(
    current: ContactDiscoveryRunStatus | str,
    target: ContactDiscoveryRunStatus | str,
) -> None:
    """Validate a Contact Discovery transition without changing persistence."""
    try:
        current_status = ContactDiscoveryRunStatus(current)
        target_status = ContactDiscoveryRunStatus(target)
    except (TypeError, ValueError) as error:
        raise EngagementValidationError(
            "Unsupported Contact Discovery status"
        ) from error

    if target_status not in _CONTACT_DISCOVERY_TRANSITIONS.get(current_status, ()):
        raise EngagementConflictError(
            f"Cannot transition Contact Discovery Run from {current_status.value} "
            f"to {target_status.value}"
        )
