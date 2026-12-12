"""Application services for Engagement definitions, runs, and strategies."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from virtual_company.config import Settings, get_settings
from virtual_company.db.models import (
    Engagement,
    EngagementRun,
    EngagementStrategy,
    EngagementTarget,
)
from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementRunStatus,
    EngagementStrategyStatus,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    EngagementCreate,
    EngagementRunCreate,
    EngagementUpdate,
    StrategyInput,
)
from virtual_company.observability.runtime import get_observability
from virtual_company.repositories.engagement import EngagementRepository
from virtual_company.repositories.engagement_run import EngagementRunRepository
from virtual_company.repositories.engagement_strategy import (
    EngagementStrategyRepository,
)
from virtual_company.repositories.workflow_execution import (
    ExecutionOwnershipLostError,
    WorkflowExecutionRepository,
)
from virtual_company.task_queue.workflow_types import WorkflowType


@dataclass(frozen=True)
class StartedEngagementRun:
    """Business run and its MVP target collection created atomically."""

    run: EngagementRun
    targets: list[EngagementTarget]


class EngagementService:
    """Coordinate Engagement ownership validation and persistence transactions."""

    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings if settings is not None else get_settings()
        self._engagements = EngagementRepository(session)
        self._runs = EngagementRunRepository(session)
        self._strategies = EngagementStrategyRepository(session)

    async def create(self, data: EngagementCreate) -> Engagement:
        async with self._session.begin():
            if not await self._engagements.lock_source_exploration(data.exploration_id):
                raise EngagementNotFoundError("Exploration not found")
            engagement = await self._engagements.create(data)
        get_observability().event("engagement_created", engagement_id=str(engagement.id))
        return engagement

    async def get_by_id(self, engagement_id: UUID) -> Engagement | None:
        return await self._engagements.get_by_id(engagement_id)

    async def list_by_exploration_id(self, exploration_id: UUID) -> list[Engagement]:
        return await self._engagements.list_by_exploration_id(exploration_id)

    async def update(
        self, engagement_id: UUID, data: EngagementUpdate
    ) -> Engagement | None:
        async with self._session.begin():
            current = await self._engagements.get_by_id_for_update(engagement_id)
            if current is None:
                return None
            if (
                "exploration_id" in data.model_fields_set
                and data.exploration_id != current.exploration_id
            ):
                if await self._engagements.has_runs(engagement_id):
                    raise EngagementConflictError(
                        "The parent Exploration cannot change while Engagement Runs exist"
                    )
                if not await self._engagements.lock_source_exploration(data.exploration_id):
                    raise EngagementNotFoundError("Exploration not found")
            updated = await self._engagements.update(current, data)
        get_observability().event("engagement_updated", engagement_id=str(updated.id))
        return updated

    async def delete(self, engagement_id: UUID) -> bool:
        async with self._session.begin():
            engagement = await self._engagements.get_by_id_for_update(engagement_id)
            if engagement is None:
                return False
            if await self._engagements.has_runs(engagement_id):
                raise EngagementConflictError(
                    "Engagement cannot be deleted while Engagement Runs exist"
                )
            await self._engagements.delete(engagement)
        get_observability().event("engagement_deleted", engagement_id=str(engagement_id))
        return True

    async def create_run(self, data: EngagementRunCreate) -> StartedEngagementRun:
        """Save a Run for direct application use without registering dispatch."""
        return await self._create_run(data, register_execution=False)

    async def prepare_queued_run(self, data: EngagementRunCreate) -> StartedEngagementRun:
        """Commit the Run and its execution together before a caller publishes."""
        return await self._create_run(data, register_execution=True)

    async def fail_queued_execution(self, run_id: UUID) -> bool:
        """Record a definitive publish rejection through the shared lifecycle."""
        async with self._session.begin():
            return await WorkflowExecutionRepository(self._session).fail_queued(
                WorkflowType.ENGAGEMENT_STRATEGY.value, run_id
            )

    async def _create_run(
        self, data: EngagementRunCreate, *, register_execution: bool
    ) -> StartedEngagementRun:
        target_data = data.targets[0]
        max_strategies = (
            data.max_strategies
            if "max_strategies" in data.model_fields_set
            else self._settings.engagement_max_strategies
        )
        async with self._session.begin():
            engagement = await self._engagements.get_by_id_for_update(
                data.engagement_id
            )
            if engagement is None:
                raise EngagementNotFoundError("Engagement not found")

            observation_exploration_id = await self._runs.exploration_id_for_observation(
                target_data.exploration_company_id
            )
            if observation_exploration_id is None:
                raise EngagementNotFoundError("Exploration company observation not found")
            if observation_exploration_id != engagement.exploration_id:
                raise EngagementOwnershipError(
                    "Exploration company observation belongs to another Exploration"
                )

            valid_hypotheses = await self._runs.hypothesis_ids_for_observation(
                target_data.exploration_company_id, target_data.hypothesis_ids
            )
            if valid_hypotheses != set(target_data.hypothesis_ids):
                raise EngagementOwnershipError(
                    "Every selected hypothesis must belong to the target observation"
                )

            run = await self._runs.create(engagement.id, max_strategies=max_strategies)
            target = await self._runs.create_target(run, target_data.exploration_company_id)
            await self._runs.create_target_hypotheses(target.id, target_data.hypothesis_ids)
            if register_execution:
                await WorkflowExecutionRepository(self._session).create_queued(
                    WorkflowType.ENGAGEMENT_STRATEGY.value, run.id
                )
            result = StartedEngagementRun(run=run, targets=[target])
        get_observability().event(
            "engagement_run_created",
            engagement_id=str(data.engagement_id),
            engagement_run_id=str(result.run.id),
            engagement_target_id=str(result.targets[0].id),
            outcome="queued",
        )
        return result

    async def get_run(
        self, engagement_id: UUID, run_id: UUID
    ) -> EngagementRun | None:
        return await self._runs.get_by_id_for_engagement(run_id, engagement_id)

    async def list_runs(self, engagement_id: UUID) -> list[EngagementRun]:
        if await self._engagements.get_by_id(engagement_id) is None:
            raise EngagementNotFoundError("Engagement not found")
        return await self._runs.list_by_engagement_id(engagement_id)

    async def list_targets(
        self, engagement_id: UUID, run_id: UUID
    ) -> list[EngagementTarget] | None:
        if await self._runs.get_by_id_for_engagement(run_id, engagement_id) is None:
            return None
        return await self._runs.list_targets(run_id)

    async def list_strategies(
        self, engagement_id: UUID, run_id: UUID, target_id: UUID
    ) -> list[EngagementStrategy] | None:
        target = await self._runs.get_target_for_run(target_id, run_id)
        if target is None:
            return None
        if await self._runs.get_by_id_for_engagement(run_id, engagement_id) is None:
            return None
        return await self._strategies.list_by_target(target_id)

    async def list_strategies_for_run(
        self, engagement_id: UUID, run_id: UUID
    ) -> list[EngagementStrategy] | None:
        if await self._runs.get_by_id_for_engagement(run_id, engagement_id) is None:
            return None
        return await self._strategies.list_by_run(run_id)

    async def get_strategy(
        self, engagement_id: UUID, run_id: UUID, strategy_id: UUID
    ) -> EngagementStrategy | None:
        return await self._strategies.get_by_id_for_run(
            strategy_id, run_id, engagement_id
        )

    async def approve_strategy(
        self, engagement_id: UUID, run_id: UUID, strategy_id: UUID
    ) -> EngagementStrategy | None:
        return await self._transition_strategy(
            engagement_id,
            run_id,
            strategy_id,
            EngagementStrategyStatus.APPROVED,
        )

    async def discard_strategy(
        self, engagement_id: UUID, run_id: UUID, strategy_id: UUID
    ) -> EngagementStrategy | None:
        return await self._transition_strategy(
            engagement_id,
            run_id,
            strategy_id,
            EngagementStrategyStatus.DISCARDED,
        )

    async def _transition_strategy(
        self,
        engagement_id: UUID,
        run_id: UUID,
        strategy_id: UUID,
        target_status: EngagementStrategyStatus,
    ) -> EngagementStrategy | None:
        async with self._session.begin():
            strategy = await self._strategies.get_by_id_for_run_for_update(
                strategy_id, run_id, engagement_id
            )
            if strategy is None:
                return None
            if strategy.status != EngagementStrategyStatus.PROPOSED.value:
                raise EngagementConflictError(
                    f"Only proposed strategies can be {target_status.value.lower()}"
                )
            updated = await self._strategies.update_status(
                strategy, target_status.value
            )
        get_observability().event(
            "engagement_strategy_status_changed",
            engagement_id=str(engagement_id),
            engagement_run_id=str(run_id),
            engagement_strategy_id=str(strategy_id),
            status=target_status.value,
        )
        return updated

    async def delete_strategy(
        self, engagement_id: UUID, run_id: UUID, strategy_id: UUID
    ) -> bool:
        async with self._session.begin():
            strategy = await self._strategies.get_by_id_for_run_for_update(
                strategy_id, run_id, engagement_id
            )
            if strategy is None:
                return False
            if await self._strategies.has_contact_discovery_runs(strategy_id):
                raise EngagementConflictError(
                    "Engagement Strategy cannot be deleted while Contact Discovery history exists"
                )
            await self._strategies.delete_hypothesis_associations(strategy_id)
            await self._strategies.delete(strategy)
        get_observability().event(
            "engagement_strategy_deleted",
            engagement_id=str(engagement_id),
            engagement_run_id=str(run_id),
            engagement_strategy_id=str(strategy_id),
        )
        return True

    async def save_proposed_strategies(
        self, target_id: UUID, strategies: list[StrategyInput], *,
        execution_id: UUID | None = None,
    ) -> list[EngagementStrategy]:
        async with self._session.begin():
            if execution_id is not None:
                target = await self._runs.get_target(target_id)
                if target is None:
                    raise ExecutionOwnershipLostError("Engagement Target no longer exists")
                await WorkflowExecutionRepository(self._session).lock_running_ownership(
                    workflow_type=WorkflowType.ENGAGEMENT_STRATEGY.value,
                    run_id=target.engagement_run_id,
                    execution_id=execution_id,
                )
            run = await self._runs.get_run_for_locked_target(target_id)
            if run is None:
                raise EngagementNotFoundError("Engagement target not found")
            existing = await self._strategies.list_by_target(target_id)
            if existing:
                raise EngagementConflictError(
                    "Strategies already exist for this target"
                )
            if len(strategies) > run.max_strategies:
                raise EngagementValidationError(
                    "Generated strategy count exceeds the Engagement Run limit"
                )
            linked_ids = {
                hypothesis_id for item in strategies for hypothesis_id in item.hypothesis_ids
            }
            if linked_ids and not linked_ids <= await self._runs.selected_hypothesis_ids(
                target_id
            ):
                raise EngagementOwnershipError(
                    "Strategy hypotheses must be selected for its Engagement target"
                )
            created = await self._strategies.create_proposed(target_id, strategies)
        get_observability().event(
            "engagement_strategies_saved",
            engagement_target_id=str(target_id),
            strategy_count=len(created),
        )
        return created

    async def finalize_strategy_selection(
        self, target_id: UUID, approved_strategy_ids: list[UUID]
    ) -> list[EngagementStrategy]:
        approved_ids = set(approved_strategy_ids)
        if len(approved_strategy_ids) != len(approved_ids):
            raise EngagementValidationError("Approved strategy identifiers must be unique")
        async with self._session.begin():
            run = await self._runs.get_run_for_locked_target(target_id)
            if run is None:
                raise EngagementNotFoundError("Engagement target not found")
            if run.status in {
                EngagementRunStatus.QUEUED.value,
                EngagementRunStatus.RUNNING.value,
            }:
                raise EngagementConflictError(
                    "Strategy selection cannot be finalized while generation is active"
                )
            strategies = await self._strategies.list_by_target(target_id)
            if any(
                strategy.status != EngagementStrategyStatus.PROPOSED.value
                for strategy in strategies
            ):
                raise EngagementConflictError(
                    "Strategy selection has already been finalized"
                )
            known_ids = {strategy.id for strategy in strategies}
            if not approved_ids <= known_ids:
                raise EngagementOwnershipError(
                    "Every approved strategy must belong to this target"
                )
            if not strategies:
                raise EngagementConflictError("No proposed strategies to finalize")
            finalized = await self._strategies.finalize_selection(target_id, approved_ids)
        get_observability().event(
            "engagement_strategy_selection_finalized",
            engagement_target_id=str(target_id),
            approved_count=len(approved_strategy_ids),
            discarded_count=len(finalized) - len(approved_strategy_ids),
        )
        return finalized

    async def delete_run(self, engagement_id: UUID, run_id: UUID) -> bool:
        async with self._session.begin():
            engagement = await self._engagements.get_by_id_for_update(engagement_id)
            if engagement is None:
                raise EngagementNotFoundError("Engagement not found")
            run = await self._runs.get_by_id_for_update(run_id)
            if run is None or run.engagement_id != engagement_id:
                return False
            if await self._runs.has_active_execution(run_id):
                raise EngagementConflictError(
                    "Engagement Run cannot be deleted while execution is active"
                )
            targets = await self._runs.lock_targets(run_id)
            strategies = await self._strategies.lock_for_targets(
                [target.id for target in targets]
            )
            if await self._runs.has_contact_discovery_runs(run_id):
                raise EngagementConflictError(
                    "Engagement Run cannot be deleted while Contact Discovery history exists"
                )
            if strategies:
                raise EngagementConflictError(
                    "Engagement Run cannot be deleted while Strategies exist"
                )
            await self._runs.delete_tree(run)
        get_observability().event(
            "engagement_run_deleted",
            engagement_id=str(engagement_id),
            engagement_run_id=str(run_id),
        )
        return True
