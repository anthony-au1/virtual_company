"""Run Strategy generation for the one Target of a claimed Engagement Run."""

from collections.abc import Callable
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from virtual_company.domain.engagement.contracts import (
    EngagementTargetStatus,
    EngagementValidationError,
)
from virtual_company.observability import get_observability
from virtual_company.repositories.engagement_run import EngagementRunRepository
from virtual_company.services.engagement_strategy_generation import (
    EngagementStrategyGenerationService,
    create_configured_engagement_strategy_generation_service,
)
from virtual_company.workflows.engagement.state import EngagementStrategyState


class EngagementStrategyWorkflow:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        create_generator: Callable[[AsyncSession], EngagementStrategyGenerationService],
    ) -> None:
        self._sessions = session_factory
        self._create_generator = create_generator
        graph = StateGraph(EngagementStrategyState)
        graph.add_node("resolve_target", self._resolve_target)
        graph.add_node("generate_strategies", self._generate_strategies)
        graph.add_edge(START, "resolve_target")
        graph.add_edge("resolve_target", "generate_strategies")
        graph.add_edge("generate_strategies", END)
        self._graph = graph.compile()

    async def run(self, run_id: UUID, execution_id: UUID) -> int:
        with get_observability().context(
            engagement_run_id=str(run_id), workflow_execution_id=str(execution_id)
        ):
            result = await self._graph.ainvoke(
                {"run_id": run_id, "execution_id": execution_id}
            )
        return result["strategy_count"]

    async def _resolve_target(self, state: EngagementStrategyState) -> dict[str, UUID]:
        async with self._sessions() as session:
            targets = await EngagementRunRepository(session).list_targets(state["run_id"])
            if len(targets) != 1 or targets[0].status != EngagementTargetStatus.RUNNING:
                raise EngagementValidationError(
                    "Engagement Strategy execution requires one running Target"
                )
            return {"target_id": targets[0].id}

    async def _generate_strategies(self, state: EngagementStrategyState) -> dict[str, int]:
        async with self._sessions() as session:
            strategies = await self._create_generator(session).generate_for_target(
                state["target_id"], execution_id=state["execution_id"]
            )
            return {"strategy_count": len(strategies)}


def create_configured_engagement_workflow(
    session_factory: async_sessionmaker[AsyncSession],
) -> EngagementStrategyWorkflow:
    return EngagementStrategyWorkflow(
        session_factory, create_configured_engagement_strategy_generation_service
    )
