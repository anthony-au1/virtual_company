"""Validation and lifecycle rules for Engagement domain contracts."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from virtual_company.domain.engagement.contracts import (
    DEFAULT_ENGAGEMENT_STRATEGIES,
    ContactDiscoveryRunStatus,
    EngagementConflictError,
    EngagementValidationError,
    validate_contact_discovery_transition,
)
from virtual_company.domain.engagement.dtos import (
    ContactDiscoveryRunCreate,
    EngagementRunCreate,
    StrategyInput,
)


def test_engagement_run_strategy_limit_default_and_bounds() -> None:
    base = {
        "engagement_id": uuid4(),
        "targets": [{"exploration_company_id": uuid4(), "hypothesis_ids": [uuid4()]}],
    }
    omitted = EngagementRunCreate(**base)
    assert omitted.max_strategies == DEFAULT_ENGAGEMENT_STRATEGIES
    assert "max_strategies" not in omitted.model_fields_set

    for value in (1, 5, 10):
        explicit = EngagementRunCreate(**base, max_strategies=value)
        assert explicit.max_strategies == value
        assert "max_strategies" in explicit.model_fields_set

    for value in (0, 11, -1, None, True, "5", 5.0):
        with pytest.raises(ValidationError, match="max_strategies"):
            EngagementRunCreate(**base, max_strategies=value)


def test_run_hypothesis_identifiers_must_be_unique() -> None:
    hypothesis_id = uuid4()
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        EngagementRunCreate(
            engagement_id=uuid4(),
            targets=[{
                "exploration_company_id": uuid4(),
                "hypothesis_ids": [hypothesis_id, hypothesis_id],
            }],
        )


@pytest.mark.parametrize("targets", [[], [{"exploration_company_id": uuid4()}] * 2])
def test_run_requires_exactly_one_mvp_target(targets: list[dict[str, object]]) -> None:
    with pytest.raises(ValidationError, match="targets"):
        EngagementRunCreate(engagement_id=uuid4(), targets=targets)


def test_strategy_target_roles_validate_unique_priorities_and_empty_is_allowed() -> None:
    common = {
        "name": "Integration strategy",
        "value_proposition": "A measurable product benefit",
        "outreach_angle": "A supported partnership opening",
    }
    assert StrategyInput(**common).target_roles == []

    with pytest.raises(ValidationError, match="priority"):
        StrategyInput(
            **common,
            target_roles=[{"role": "CTO", "priority": True, "reason": "Owns technology"}],
        )

    with pytest.raises(ValidationError, match="priorities must be unique"):
        StrategyInput(
            **common,
            target_roles=[
                {"role": "CTO", "priority": 1, "reason": "Owns technology"},
                {"role": "VP Product", "priority": 1, "reason": "Owns product"},
            ],
        )


def test_contact_discovery_create_dto_does_not_accept_lifecycle_timestamps() -> None:
    with pytest.raises(ValidationError, match="started_at"):
        ContactDiscoveryRunCreate(
            engagement_strategy_id=uuid4(),
            started_at=None,
        )


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ContactDiscoveryRunStatus.QUEUED, ContactDiscoveryRunStatus.RUNNING),
        (ContactDiscoveryRunStatus.QUEUED, ContactDiscoveryRunStatus.FAILED),
        (ContactDiscoveryRunStatus.RUNNING, ContactDiscoveryRunStatus.COMPLETED),
        (ContactDiscoveryRunStatus.RUNNING, ContactDiscoveryRunStatus.FAILED),
        (ContactDiscoveryRunStatus.RUNNING, ContactDiscoveryRunStatus.CANCELLED),
    ],
)
def test_contact_discovery_allows_approved_transitions(current, target) -> None:
    validate_contact_discovery_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ContactDiscoveryRunStatus.QUEUED, ContactDiscoveryRunStatus.CANCELLED),
        (ContactDiscoveryRunStatus.COMPLETED, ContactDiscoveryRunStatus.RUNNING),
        (ContactDiscoveryRunStatus.FAILED, ContactDiscoveryRunStatus.COMPLETED),
        (ContactDiscoveryRunStatus.CANCELLED, ContactDiscoveryRunStatus.RUNNING),
    ],
)
def test_contact_discovery_rejects_unsupported_or_terminal_transitions(
    current, target
) -> None:
    with pytest.raises(EngagementConflictError):
        validate_contact_discovery_transition(current, target)


def test_contact_discovery_transition_rejects_unknown_status() -> None:
    with pytest.raises(EngagementValidationError, match="Unsupported"):
        validate_contact_discovery_transition("READY", "RUNNING")
