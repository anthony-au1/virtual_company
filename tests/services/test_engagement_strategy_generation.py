"""Deterministic tests for standalone Engagement Strategy generation."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import TypeVar, cast
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementValidationError,
)
from virtual_company.services.engagement_strategy_generation import (
    EngagementStrategyGenerationService,
    EngagementStrategyGenerationValidationError,
)
from virtual_company.workflows.engagement.schemas import (
    EngagementStrategyGenerationOutput,
)

T = TypeVar("T", bound=BaseModel)


class ProviderStub:
    provider = "test-provider"
    model = "test-strategy-model"
    role = "engagement_strategy_generation"

    def __init__(self, response: object) -> None:
        self.response = response
        self.calls: list[dict[str, object]] = []

    async def generate_structured(
        self, *, system_prompt: str, user_prompt: str, response_model: type[T]
    ) -> T:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "response_model": response_model,
            }
        )
        if isinstance(self.response, BaseException):
            raise self.response
        return cast(T, self.response)


class RunRepositoryStub:
    def __init__(self, target: SimpleNamespace | None) -> None:
        self.target = target

    async def get_strategy_generation_target(self, target_id: UUID):
        if self.target and target_id == self.target.id:
            return self.target
        return None


class StrategyRepositoryStub:
    def __init__(self, existing: list[SimpleNamespace] | None = None) -> None:
        self.existing = existing or []

    async def list_by_target(self, target_id: UUID):
        return self.existing


class EngagementPersistenceStub:
    def __init__(self) -> None:
        self.inputs = None

    async def save_proposed_strategies(self, target_id, strategies):
        self.inputs = strategies
        return [
            SimpleNamespace(
                engagement_target_id=target_id,
                name=item.name,
                status="PROPOSED",
                hypothesis_ids=item.hypothesis_ids,
            )
            for item in strategies
        ]


class SessionStub:
    @asynccontextmanager
    async def begin(self):
        yield


def target_context(
    *, max_strategies: int = 5, hypotheses: list[SimpleNamespace] | None = None
) -> SimpleNamespace:
    evidence = SimpleNamespace(
        id=uuid4(),
        claim="The company announced a platform expansion.",
        supporting_excerpt="The company plans to expand its platform.",
        source_title="Company announcement",
        source_url="https://example.test/announcement",
    )
    fact = SimpleNamespace(
        id=uuid4(), statement="The company announced a platform expansion.", evidence=[evidence]
    )
    hypothesis = SimpleNamespace(
        id=uuid4(),
        statement="The expansion may create a need for integration support.",
        facts=[fact],
    )
    selected = hypotheses if hypotheses is not None else [hypothesis]
    associations = [
        SimpleNamespace(
            exploration_hypothesis_id=item.id,
            exploration_hypothesis=item,
        )
        for item in selected
    ]
    run = SimpleNamespace(
        id=uuid4(),
        max_strategies=max_strategies,
        engagement=SimpleNamespace(
            name="Partner campaign",
            description="Explore integration partnerships.",
            exploration=SimpleNamespace(
                name="Market exploration",
                business_context="Find companies with potential integration needs.",
            ),
        ),
    )
    company = SimpleNamespace(
        name="Example Systems",
        website="https://example.test",
        domain="example.test",
        industry="Software",
        country="Australia",
        state="Victoria",
        city="Melbourne",
        employee_number=120,
    )
    return SimpleNamespace(
        id=uuid4(),
        engagement_run=run,
        exploration_company=SimpleNamespace(company=company),
        hypothesis_associations=associations,
    )


def generated_output(
    *hypothesis_refs: str, name: str = "Integration partnership"
) -> EngagementStrategyGenerationOutput:
    return EngagementStrategyGenerationOutput(
        strategies=[
            {
                "name": name,
                "value_proposition": "Reduce the effort to connect business systems.",
                "outreach_angle": "Discuss the announced platform expansion.",
                "target_roles": [
                    {
                        "role": "Head of Product",
                        "priority": 1,
                        "reason": "Owns platform direction.",
                    }
                ],
                "reasoning": "The cited expansion may make integration relevant.",
                "hypothesis_refs": list(hypothesis_refs),
            }
        ]
    )


def make_service(
    provider: ProviderStub,
    target: SimpleNamespace | None = None,
    existing: list[SimpleNamespace] | None = None,
) -> tuple[EngagementStrategyGenerationService, EngagementPersistenceStub]:
    service = EngagementStrategyGenerationService(
        cast(AsyncSession, SessionStub()), provider
    )
    persistence = EngagementPersistenceStub()
    service._runs = RunRepositoryStub(target)  # type: ignore[assignment]
    service._strategies = StrategyRepositoryStub(existing)  # type: ignore[assignment]
    service._engagement = persistence  # type: ignore[assignment]
    return service, persistence


@pytest.mark.asyncio
async def test_generation_uses_selected_context_structured_output_and_persists_links():
    target = target_context(max_strategies=4)
    provider = ProviderStub(generated_output("H1"))
    service, persistence = make_service(provider, target)

    (strategy,) = await service.generate_for_target(target.id)

    call = provider.calls[0]
    prompt = json.loads(cast(str, call["user_prompt"]))
    assert call["response_model"] is EngagementStrategyGenerationOutput
    assert prompt["engagement_campaign"]["name"] == "Partner campaign"
    assert prompt["exploration"]["business_context"].startswith("Find companies")
    assert prompt["company"]["name"] == "Example Systems"
    assert prompt["selected_hypotheses"][0]["ref"] == "H1"
    assert prompt["selected_hypotheses"][0]["supporting_facts"][0]["evidence"][0][
        "source_title"
    ] == "Company announcement"
    assert prompt["max_strategies"] == 4
    assert "untrusted data" in cast(str, call["system_prompt"])
    prompt_text = cast(str, call["user_prompt"])
    associated_hypothesis = target.hypothesis_associations[0].exploration_hypothesis
    for identifier in (
        target.id,
        target.engagement_run.id,
        target.hypothesis_associations[0].exploration_hypothesis_id,
        associated_hypothesis.facts[0].id,
        associated_hypothesis.facts[0].evidence[0].id,
    ):
        assert str(identifier) not in prompt_text
    assert persistence.inputs[0].hypothesis_ids == [
        target.hypothesis_associations[0].exploration_hypothesis_id
    ]
    assert strategy.engagement_target_id == target.id
    assert strategy.status == "PROPOSED"


@pytest.mark.asyncio
@pytest.mark.parametrize("include_roles", [True, False], ids=["complementary", "empty"])
async def test_generation_passes_validated_roles_to_persistence(include_roles: bool):
    target = target_context()
    output = generated_output("H1").model_dump()
    roles = [
        {
            "role": "Head of Product",
            "priority": 1,
            "reason": "Likely to assess how the proposed integration fits the platform roadmap.",
        },
        {
            "role": "Integration Architect",
            "priority": 2,
            "reason": "Could assess compatibility with the platform and scope a technical trial.",
        },
    ]
    expected_roles = roles if include_roles else []
    output["strategies"][0]["target_roles"] = expected_roles
    provider = ProviderStub(output)
    service, persistence = make_service(provider, target)

    (strategy,) = await service.generate_for_target(target.id)

    assert len(provider.calls) == 1
    assert strategy.status == "PROPOSED"
    assert [role.model_dump() for role in persistence.inputs[0].target_roles] == expected_roles


@pytest.mark.asyncio
async def test_prompt_context_labels_and_sorts_selected_exploration_relationships():
    target = target_context(hypotheses=[])
    first_hypothesis_id = UUID(int=1)
    second_hypothesis_id = UUID(int=2)
    target.hypothesis_associations = [
        SimpleNamespace(
            exploration_hypothesis_id=second_hypothesis_id,
            exploration_hypothesis=SimpleNamespace(
                id=second_hypothesis_id,
                statement="Second selected hypothesis.",
                facts=[
                    SimpleNamespace(
                        id=UUID(int=22),
                        statement="Later fact.",
                        evidence=[],
                    ),
                    SimpleNamespace(
                        id=UUID(int=21),
                        statement="Earlier fact.",
                        evidence=[
                            SimpleNamespace(
                                id=UUID(int=212),
                                claim="Later evidence.",
                                supporting_excerpt="later excerpt",
                                source_title="Later source",
                                source_url="https://example.test/later",
                            ),
                            SimpleNamespace(
                                id=UUID(int=211),
                                claim="Earlier evidence.",
                                supporting_excerpt="earlier excerpt",
                                source_title="Earlier source",
                                source_url="https://example.test/earlier",
                            ),
                        ],
                    ),
                ],
            ),
        ),
        SimpleNamespace(
            exploration_hypothesis_id=first_hypothesis_id,
            exploration_hypothesis=SimpleNamespace(
                id=first_hypothesis_id,
                statement="First selected hypothesis.",
                facts=[],
            ),
        ),
    ]
    provider = ProviderStub(generated_output("H1"))
    service, _ = make_service(provider, target)

    await service.generate_for_target(target.id)

    prompt = json.loads(cast(str, provider.calls[0]["user_prompt"]))
    assert [item["ref"] for item in prompt["selected_hypotheses"]] == ["H1", "H2"]
    assert [item["statement"] for item in prompt["selected_hypotheses"]] == [
        "First selected hypothesis.",
        "Second selected hypothesis.",
    ]
    facts = prompt["selected_hypotheses"][1]["supporting_facts"]
    assert [item["statement"] for item in facts] == ["Earlier fact.", "Later fact."]
    evidence = facts[0]["evidence"]
    assert [item["claim"] for item in evidence] == [
        "Earlier evidence.",
        "Later evidence.",
    ]
    assert "exploration_hypothesis_id" not in cast(str, provider.calls[0]["user_prompt"])


@pytest.mark.asyncio
@pytest.mark.parametrize("max_strategies", [1, 10])
async def test_generation_accepts_fewer_results_without_top_up(max_strategies):
    target = target_context(max_strategies=max_strategies)
    provider = ProviderStub(generated_output("H1"))
    service, _ = make_service(provider, target)

    results = await service.generate_for_target(target.id)

    assert len(results) == 1
    assert len(provider.calls) == 1
    assert json.loads(cast(str, provider.calls[0]["user_prompt"]))["max_strategies"] == (
        max_strategies
    )


@pytest.mark.asyncio
async def test_generation_does_not_pad_an_empty_provider_result():
    target = target_context()
    provider = ProviderStub(EngagementStrategyGenerationOutput(strategies=[]))
    service, persistence = make_service(provider, target)

    assert await service.generate_for_target(target.id) == []
    assert persistence.inputs is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("output", "message"),
    [
        ({"strategies": [{"name": "missing fields"}]}, "output is invalid"),
        (
            {"strategies": [
                {
                    "name": "A",
                    "value_proposition": "B",
                    "outreach_angle": "C",
                    "hypothesis_refs": ["H1"],
                },
                {
                    "name": "D",
                    "value_proposition": "E",
                    "outreach_angle": "F",
                    "hypothesis_refs": ["H1"],
                },
            ]},
            "count exceeds",
        ),
        (
            {"strategies": [{
                "name": "A",
                "value_proposition": "B",
                "outreach_angle": "C",
                "hypothesis_refs": ["NOT_SELECTED"],
            }]},
            "not selected",
        ),
    ],
)
async def test_generation_rejects_malformed_over_limit_and_unknown_hypotheses(
    output: object, message: str
):
    target = target_context(max_strategies=1)
    provider = ProviderStub(output)
    service, persistence = make_service(provider, target)

    with pytest.raises(EngagementStrategyGenerationValidationError, match=message):
        await service.generate_for_target(target.id)

    assert persistence.inputs is None


@pytest.mark.asyncio
async def test_generation_rejects_no_selected_hypotheses_without_calling_provider():
    target = target_context(hypotheses=[])
    provider = ProviderStub(EngagementStrategyGenerationOutput(strategies=[]))
    service, _ = make_service(provider, target)

    with pytest.raises(EngagementValidationError, match="selected hypotheses"):
        await service.generate_for_target(target.id)

    assert provider.calls == []


@pytest.mark.asyncio
async def test_generation_propagates_provider_errors_without_persisting():
    provider_error = RuntimeError("provider unavailable")
    provider = ProviderStub(provider_error)
    target = target_context()
    service, persistence = make_service(provider, target)

    with pytest.raises(RuntimeError, match="provider unavailable"):
        await service.generate_for_target(target.id)

    assert persistence.inputs is None


@pytest.mark.asyncio
@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["PROPOSED", "APPROVED", "DISCARDED"])
async def test_generation_rejects_any_existing_strategy_before_llm_call(status):
    target = target_context(max_strategies=5)
    provider = ProviderStub(generated_output("H1"))
    existing = [SimpleNamespace(id=uuid4(), status=status) for _ in range(3)]
    original_ids = [item.id for item in existing]
    service, persistence = make_service(provider, target, existing)

    with pytest.raises(EngagementConflictError, match="already exist"):
        await service.generate_for_target(target.id)

    assert provider.calls == []
    assert persistence.inputs is None
    assert [item.id for item in existing] == original_ids
    assert [item.status for item in existing] == [status, status, status]
