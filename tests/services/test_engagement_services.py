"""Unit tests for Engagement domain service ownership boundaries."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest

from virtual_company.config import Settings
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    ContactDiscoveryRunCreate,
    EngagementRunCreate,
    StrategyInput,
)
from virtual_company.services.engagement import EngagementService
from virtual_company.services.engagement_contact import EngagementContactService


class SessionStub:
    def __init__(self) -> None:
        self.aborted = False

    @asynccontextmanager
    async def begin(self):
        try:
            yield
        except Exception:
            self.aborted = True
            raise


class EngagementRepositoryStub:
    def __init__(self, engagement: object | None) -> None:
        self.engagement = engagement

    async def get_by_id_for_update(self, engagement_id):
        if self.engagement is not None and self.engagement.id == engagement_id:
            return self.engagement
        return None

    async def get_by_id(self, engagement_id):
        return await self.get_by_id_for_update(engagement_id)

    async def lock_source_exploration(self, exploration_id):
        return True

    async def has_runs(self, engagement_id):
        return False


class EngagementRunRepositoryStub:
    def __init__(self, *, exploration_id, valid_hypotheses, max_strategies=5):
        self.exploration_id = exploration_id
        self.valid_hypotheses = valid_hypotheses
        self.max_strategies = max_strategies
        self.run_status = "COMPLETED"
        self.created = False
        self.associations: list = []
        self.target = SimpleNamespace(id=uuid4(), engagement_run_id=uuid4())
        self.run = None
        self.active = False
        self.has_discovery_history = False
        self.deleted = False

    async def get_by_id_for_update(self, run_id):
        return self.run if self.run is not None and self.run.id == run_id else None

    async def has_active_execution(self, run_id):
        return self.active

    async def lock_targets(self, run_id):
        return [self.target] if self.target.engagement_run_id == run_id else []

    async def has_contact_discovery_runs(self, run_id):
        return self.has_discovery_history

    async def delete_tree(self, run):
        self.deleted = True

    async def exploration_id_for_observation(self, observation_id):
        return self.exploration_id

    async def eligible_observation_for_engagement(self, observation_id, exploration_id):
        return True

    async def hypothesis_ids_for_observation(self, observation_id, hypothesis_ids):
        return self.valid_hypotheses & set(hypothesis_ids)

    async def create(self, engagement_id, *, max_strategies):
        self.created = True
        return SimpleNamespace(
            id=uuid4(), engagement_id=engagement_id, max_strategies=max_strategies
        )

    async def create_target(self, run, observation_id):
        self.target.engagement_run_id = run.id
        return self.target

    async def create_target_hypotheses(self, target_id, hypothesis_ids):
        self.associations = list(hypothesis_ids)

    async def selected_hypothesis_ids(self, target_id):
        return self.valid_hypotheses

    async def get_run_for_locked_target(self, target_id):
        if target_id == self.target.id:
            return SimpleNamespace(
                max_strategies=self.max_strategies, status=self.run_status
            )
        return None


class EngagementStrategyRepositoryStub:
    def __init__(self) -> None:
        self.items: list[SimpleNamespace] = []
        self.discovery_history: set = set()
        self.deleted_associations: list = []

    async def create_proposed(self, target_id, strategies):
        for item in strategies:
            self.items.append(
                SimpleNamespace(
                    id=uuid4(),
                    engagement_target_id=target_id,
                    status="PROPOSED",
                    hypothesis_ids=item.hypothesis_ids,
                    name=item.name,
                    value_proposition=item.value_proposition,
                    outreach_angle=item.outreach_angle,
                    target_roles=[role.model_dump() for role in item.target_roles],
                    reasoning=item.reasoning,
                )
            )
        return self.items

    async def list_by_target(self, target_id):
        return [item for item in self.items if item.engagement_target_id == target_id]

    async def finalize_selection(self, target_id, approved_ids):
        for item in self.items:
            if item.engagement_target_id == target_id:
                item.status = "APPROVED" if item.id in approved_ids else "DISCARDED"
        return await self.list_by_target(target_id)

    async def get_by_id_for_update(self, strategy_id):
        return next((item for item in self.items if item.id == strategy_id), None)

    async def get_discovery_context(self, strategy_id):
        return await self.get_by_id_for_update(strategy_id)

    async def get_by_id_for_run(self, strategy_id, run_id, engagement_id):
        return await self.get_by_id_for_update(strategy_id)

    async def get_by_id_for_run_for_update(self, strategy_id, run_id, engagement_id):
        return await self.get_by_id_for_update(strategy_id)

    async def list_by_run(self, run_id):
        return self.items.copy()

    async def update_status(self, strategy, status):
        strategy.status = status
        return strategy

    async def has_contact_discovery_runs(self, strategy_id):
        return strategy_id in self.discovery_history

    async def delete_hypothesis_associations(self, strategy_id):
        self.deleted_associations.append(strategy_id)

    async def delete(self, strategy):
        self.items.remove(strategy)

    async def lock_for_targets(self, target_ids):
        return [item for item in self.items if item.engagement_target_id in target_ids]


def strategy_input(*, hypothesis_ids=()) -> StrategyInput:
    return StrategyInput(
        name="Integration strategy",
        value_proposition="A measurable product benefit",
        outreach_angle="A supported partnership opening",
        hypothesis_ids=list(hypothesis_ids),
    )


def make_engagement_service(*, source_exploration_id, valid_hypotheses, settings=None):
    session = SessionStub()
    service = EngagementService(session, settings=settings)  # type: ignore[arg-type]
    service._engagements = EngagementRepositoryStub(
        SimpleNamespace(id=uuid4(), exploration_id=source_exploration_id)
    )
    service._runs = EngagementRunRepositoryStub(
        exploration_id=source_exploration_id,
        valid_hypotheses=valid_hypotheses,
    )
    service._strategies = EngagementStrategyRepositoryStub()
    return service, session


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statuses", [["PROPOSED"], ["APPROVED"], ["DISCARDED"], ["PROPOSED", "APPROVED"]]
)
async def test_run_deletion_is_blocked_while_any_strategy_exists(statuses):
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(), valid_hypotheses=set()
    )
    run_id = uuid4()
    service._runs.run = SimpleNamespace(
        id=run_id, engagement_id=service._engagements.engagement.id
    )
    service._runs.target.engagement_run_id = run_id
    service._strategies.items.extend(
        SimpleNamespace(
            id=uuid4(),
            engagement_target_id=service._runs.target.id,
            status=status,
        )
        for status in statuses
    )

    with pytest.raises(EngagementConflictError, match="while Strategies exist"):
        await service.delete_run(service._engagements.engagement.id, run_id)

    assert not service._runs.deleted
    assert len(service._strategies.items) == len(statuses)


@pytest.mark.asyncio
async def test_run_deletion_allows_empty_target_and_preserves_lifecycle_guards():
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(), valid_hypotheses=set()
    )
    run_id = uuid4()
    service._runs.run = SimpleNamespace(
        id=run_id, engagement_id=service._engagements.engagement.id
    )
    service._runs.target.engagement_run_id = run_id

    assert await service.delete_run(service._engagements.engagement.id, run_id)
    assert service._runs.deleted

    service._runs.deleted = False
    service._runs.active = True
    with pytest.raises(EngagementConflictError, match="execution is active"):
        await service.delete_run(service._engagements.engagement.id, run_id)
    service._runs.active = False
    service._runs.has_discovery_history = True
    with pytest.raises(EngagementConflictError, match="Contact Discovery history"):
        await service.delete_run(service._engagements.engagement.id, run_id)


@pytest.mark.asyncio
async def test_run_deletion_preserves_missing_run_and_campaign_validation():
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(), valid_hypotheses=set()
    )

    assert not await service.delete_run(service._engagements.engagement.id, uuid4())
    with pytest.raises(EngagementNotFoundError, match="Engagement not found"):
        await service.delete_run(uuid4(), uuid4())


@pytest.mark.asyncio
async def test_run_creation_validates_exploration_and_persists_selected_hypotheses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ENGAGEMENT_MAX_STRATEGIES", raising=False)
    exploration_id = uuid4()
    hypothesis_id = uuid4()
    service, _ = make_engagement_service(
        source_exploration_id=exploration_id,
        valid_hypotheses={hypothesis_id},
        settings=Settings(),
    )
    engagement_id = service._engagements.engagement.id
    observation_id = uuid4()

    result = await service.create_run(
        EngagementRunCreate(
            engagement_id=engagement_id,
            targets=[
                {
                    "exploration_company_id": observation_id,
                    "hypothesis_ids": [hypothesis_id],
                }
            ],
        )
    )

    assert result.run.max_strategies == 5
    assert result.run.engagement_id == engagement_id
    assert service._runs.associations == [hypothesis_id]


@pytest.mark.asyncio
async def test_run_creation_rejects_cross_exploration_observation_and_rolls_back():
    service, session = make_engagement_service(
        source_exploration_id=uuid4(),
        valid_hypotheses=set(),
    )
    service._runs.exploration_id = uuid4()

    with pytest.raises(EngagementOwnershipError, match="another Exploration"):
        await service.create_run(
            EngagementRunCreate(
                engagement_id=service._engagements.engagement.id,
                targets=[
                    {"exploration_company_id": uuid4(), "hypothesis_ids": [uuid4()]}
                ],
            )
        )

    assert session.aborted is True
    assert service._runs.created is False


@pytest.mark.asyncio
async def test_run_creation_rejects_hypothesis_outside_target_observation():
    exploration_id = uuid4()
    service, _ = make_engagement_service(
        source_exploration_id=exploration_id,
        valid_hypotheses=set(),
    )

    with pytest.raises(EngagementOwnershipError, match="selected hypothesis"):
        await service.create_run(
            EngagementRunCreate(
                engagement_id=service._engagements.engagement.id,
                targets=[
                    {
                        "exploration_company_id": uuid4(),
                        "hypothesis_ids": [uuid4()],
                    }
                ],
            )
        )


@pytest.mark.asyncio
async def test_strategy_persistence_checks_provenance_and_run_limit():
    hypothesis_id = uuid4()
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(),
        valid_hypotheses={hypothesis_id},
    )
    target_id = service._runs.target.id

    with pytest.raises(EngagementOwnershipError, match="selected for its"):
        await service.save_proposed_strategies(
            target_id, [strategy_input(hypothesis_ids=[uuid4()])]
        )

    strategies = await service.save_proposed_strategies(
        target_id, [strategy_input(hypothesis_ids=[hypothesis_id])]
    )
    assert len(strategies) == 1
    assert strategies[0].status == "PROPOSED"

    for status in ("PROPOSED", "APPROVED", "DISCARDED"):
        strategies[0].status = status
        with pytest.raises(EngagementConflictError, match="already exist"):
            await service.save_proposed_strategies(target_id, [strategy_input()])
        assert service._strategies.items == strategies
        assert strategies[0].status == status

    service._strategies.items.clear()
    service._runs.max_strategies = 1
    with pytest.raises(EngagementValidationError, match="exceeds"):
        await service.save_proposed_strategies(
            target_id, [strategy_input(), strategy_input()]
        )


@pytest.mark.asyncio
async def test_strategy_selection_is_atomic_and_rejects_foreign_identifiers():
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(),
        valid_hypotheses=set(),
    )
    target_id = service._runs.target.id
    strategies = await service.save_proposed_strategies(
        target_id, [strategy_input(), strategy_input()]
    )

    with pytest.raises(EngagementOwnershipError, match="belong to this target"):
        await service.finalize_strategy_selection(target_id, [uuid4()])

    result = await service.finalize_strategy_selection(target_id, [strategies[0].id])
    assert [item.status for item in result] == ["APPROVED", "DISCARDED"]

    with pytest.raises(EngagementConflictError, match="already been finalized"):
        await service.finalize_strategy_selection(target_id, [strategies[0].id])


@pytest.mark.asyncio
async def test_strategy_selection_cannot_finalize_while_generation_is_active():
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(),
        valid_hypotheses=set(),
    )
    target_id = service._runs.target.id
    strategies = await service.save_proposed_strategies(target_id, [strategy_input()])
    service._runs.run_status = "RUNNING"

    with pytest.raises(EngagementConflictError, match="generation is active"):
        await service.finalize_strategy_selection(target_id, [strategies[0].id])


@pytest.mark.asyncio
async def test_strategy_selection_requires_proposals_and_allows_discarding_them_all() -> (
    None
):
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(), valid_hypotheses=set()
    )
    target_id = service._runs.target.id

    with pytest.raises(EngagementConflictError, match="No proposed strategies"):
        await service.finalize_strategy_selection(target_id, [])

    await service.save_proposed_strategies(target_id, [strategy_input()])
    (discarded,) = await service.finalize_strategy_selection(target_id, [])
    assert discarded.status == "DISCARDED"


@pytest.mark.asyncio
async def test_individual_strategy_approval_and_discard_are_terminal():
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(), valid_hypotheses=set()
    )
    campaign_id = service._engagements.engagement.id
    run = SimpleNamespace(id=uuid4(), engagement_id=campaign_id)
    service._runs.run = run
    service._runs.target.engagement_run_id = run.id
    strategy, second = await service.save_proposed_strategies(
        service._runs.target.id, [strategy_input(), strategy_input()]
    )

    approved = await service.approve_strategy(campaign_id, run.id, strategy.id)
    assert approved is strategy
    assert strategy.status == "APPROVED"
    assert second.status == "PROPOSED"
    with pytest.raises(EngagementConflictError, match="proposed"):
        await service.approve_strategy(campaign_id, run.id, strategy.id)
    with pytest.raises(EngagementConflictError, match="proposed"):
        await service.discard_strategy(campaign_id, run.id, strategy.id)
    assert strategy.status == "APPROVED"
    discarded = await service.discard_strategy(campaign_id, run.id, second.id)
    assert discarded is second
    assert second.status == "DISCARDED"
    with pytest.raises(EngagementConflictError, match="proposed"):
        await service.approve_strategy(campaign_id, run.id, second.id)
    with pytest.raises(EngagementConflictError, match="proposed"):
        await service.discard_strategy(campaign_id, run.id, second.id)
    assert strategy.status == "APPROVED"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["PROPOSED", "APPROVED", "DISCARDED"])
async def test_strategy_deletion_is_explicit_and_blocks_all_discovery_history(status):
    service, _ = make_engagement_service(
        source_exploration_id=uuid4(), valid_hypotheses=set()
    )
    campaign_id = service._engagements.engagement.id
    run = SimpleNamespace(id=uuid4(), engagement_id=campaign_id)
    service._runs.run = run
    service._runs.target.engagement_run_id = run.id
    (strategy,) = await service.save_proposed_strategies(
        service._runs.target.id, [strategy_input()]
    )
    strategy.status = status

    service._strategies.discovery_history.add(strategy.id)
    with pytest.raises(EngagementConflictError, match="Contact Discovery history"):
        await service.delete_strategy(campaign_id, run.id, strategy.id)
    assert strategy in service._strategies.items
    assert service._strategies.deleted_associations == []

    service._strategies.discovery_history.clear()
    assert await service.delete_strategy(campaign_id, run.id, strategy.id)
    assert strategy not in service._strategies.items
    assert service._strategies.deleted_associations == [strategy.id]


class ContactRepositoryStub:
    def __init__(self):
        self.run = SimpleNamespace(id=uuid4(), started_at=None, completed_at=None)
        self.active = False
        self.has_drafts = False
        self.created = 0

    async def create_discovery_run(self, data):
        self.created += 1
        return self.run

    async def get_discovery_run_for_update(self, run_id):
        return self.run if run_id == self.run.id else None

    async def has_active_execution(self, run_id):
        return self.active

    async def has_drafts_for_discovery_run(self, run_id):
        return self.has_drafts


@pytest.mark.asyncio
async def test_contact_discovery_requires_approved_strategy_and_starts_without_timestamps(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        "virtual_company.services.engagement_contact_discovery._project_context",
        lambda _strategy: None,
    )
    session = SessionStub()
    service = EngagementContactService(session)  # type: ignore[arg-type]
    service._contacts = ContactRepositoryStub()
    service._strategies = EngagementStrategyRepositoryStub()
    strategy = SimpleNamespace(id=uuid4(), status="PROPOSED", target_roles=[])
    service._strategies.items.append(strategy)

    with pytest.raises(EngagementConflictError, match="approved strategy"):
        await service.create_discovery_run(
            ContactDiscoveryRunCreate(engagement_strategy_id=strategy.id),
            engagement_id=uuid4(),
            engagement_run_id=uuid4(),
        )

    strategy.status = "APPROVED"
    strategy.target_roles = [
        {"role": "CTO", "priority": 1, "reason": "Technical decisions"}
    ]
    run = await service.create_discovery_run(
        ContactDiscoveryRunCreate(engagement_strategy_id=strategy.id),
        engagement_id=uuid4(),
        engagement_run_id=uuid4(),
    )
    assert run.started_at is None
    assert run.completed_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize("roles", [None, []])
async def test_contact_discovery_run_creation_rejects_missing_roles(roles):
    service = EngagementContactService(SessionStub())  # type: ignore[arg-type]
    service._contacts = ContactRepositoryStub()
    service._strategies = EngagementStrategyRepositoryStub()
    strategy = SimpleNamespace(id=uuid4(), status="APPROVED", target_roles=roles)
    service._strategies.items.append(strategy)

    with pytest.raises(ContactDiscoveryTargetRolesRequiredError) as error:
        await service.create_discovery_run(
            ContactDiscoveryRunCreate(engagement_strategy_id=strategy.id),
            engagement_id=uuid4(),
            engagement_run_id=uuid4(),
        )

    assert error.value.code == "CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED"
    assert service._contacts.created == 0
    assert strategy.status == "APPROVED"


@pytest.mark.asyncio
async def test_invalid_role_is_rejected_when_another_role_is_valid(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        "virtual_company.services.engagement_contact_discovery._project_context",
        lambda _strategy: None,
    )
    service = EngagementContactService(SessionStub())  # type: ignore[arg-type]
    service._contacts = ContactRepositoryStub()
    service._strategies = EngagementStrategyRepositoryStub()
    strategy = SimpleNamespace(
        id=uuid4(),
        status="APPROVED",
        target_roles=[
            {"role": "  ", "priority": 2, "reason": " "},
            {"role": "CTO", "priority": 1, "reason": "Technical decisions"},
        ],
    )
    service._strategies.items.append(strategy)

    with pytest.raises(EngagementValidationError, match="Invalid Contact Discovery target roles"):
        await service.create_discovery_run(
            ContactDiscoveryRunCreate(engagement_strategy_id=strategy.id),
            engagement_id=uuid4(),
            engagement_run_id=uuid4(),
        )
    assert service._contacts.created == 0


@pytest.mark.asyncio
async def test_discovery_deletion_is_blocked_by_drafts_or_active_execution():
    service = EngagementContactService(SessionStub())  # type: ignore[arg-type]
    service._contacts = ContactRepositoryStub()
    service._contacts.has_drafts = True

    with pytest.raises(EngagementConflictError, match="saved Outreach Drafts"):
        await service.delete_discovery_run(service._contacts.run.id)

    service._contacts.has_drafts = False
    service._contacts.active = True
    with pytest.raises(EngagementConflictError, match="execution is active"):
        await service.delete_discovery_run(service._contacts.run.id)
