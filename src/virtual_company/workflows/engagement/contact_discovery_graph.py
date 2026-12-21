"""Thin LangGraph orchestration for an existing Contact Discovery Run."""

import asyncio
from collections.abc import Callable
from time import perf_counter
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryRunStatus,
    EngagementNotFoundError,
    EngagementValidationError,
)
from virtual_company.observability import get_observability
from virtual_company.repositories.engagement_contact import EngagementContactRepository
from virtual_company.services.engagement_contact_discovery import (
    EngagementContactDiscoveryService,
    create_configured_engagement_contact_discovery_service,
)
from virtual_company.workflows.engagement.state import EngagementContactDiscoveryState


class EngagementContactDiscoveryWorkflow:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        create_discovery: Callable[[AsyncSession], EngagementContactDiscoveryService],
    ) -> None:
        self._sessions = session_factory
        self._create_discovery = create_discovery
        graph = StateGraph(EngagementContactDiscoveryState)
        graph.add_node("resolve_discovery", self._resolve_discovery)
        graph.add_node("discover_contacts", self._discover_contacts)
        graph.add_edge(START, "resolve_discovery")
        graph.add_edge("resolve_discovery", "discover_contacts")
        graph.add_edge("discover_contacts", END)
        self._graph = graph.compile()

    async def run(self, discovery_run_id: UUID, execution_id: UUID) -> int:
        result = await self._graph.ainvoke(
            {
                "discovery_run_id": discovery_run_id,
                "execution_id": execution_id,
            }
        )
        return result["contact_count"]

    async def _resolve_discovery(
        self, state: EngagementContactDiscoveryState
    ) -> dict[str, UUID]:
        started = perf_counter()
        async with self._sessions() as session:
            try:
                run = await EngagementContactRepository(session).get_discovery_run(
                    state["discovery_run_id"]
                )
                if run is None:
                    raise EngagementNotFoundError("Contact Discovery Run not found")
                if run.status != ContactDiscoveryRunStatus.RUNNING.value:
                    raise EngagementValidationError(
                        "Contact Discovery Run is not running"
                    )
                return {"strategy_id": run.engagement_strategy_id}
            except BaseException as error:
                get_observability().event(
                    "engagement_contact_discovery_summary",
                    engagement_contact_discovery_run_id=str(state["discovery_run_id"]),
                    workflow_execution_id=str(state["execution_id"]),
                    terminal_outcome=(
                        "cancelled"
                        if isinstance(error, asyncio.CancelledError)
                        else "failed"
                    ),
                    failure_stage="resolve_discovery",
                    error_category=type(error).__name__,
                    total_duration_ms=int((perf_counter() - started) * 1000),
                    stage_outcomes={
                        "context": "not_reached",
                        "query_generation": "not_reached",
                        "source_discovery": "not_reached",
                        "fetching": "not_reached",
                        "extraction": "not_reached",
                        "grounding": "not_reached",
                        "deduplication": "not_reached",
                        "ranking": "not_reached",
                        "persistence": "not_reached",
                    },
                )
                raise

    async def _discover_contacts(
        self, state: EngagementContactDiscoveryState
    ) -> dict[str, int]:
        async with self._sessions() as session:
            initialization_started = perf_counter()
            try:
                discovery = self._create_discovery(session)
            except Exception as error:
                get_observability().event(
                    "engagement_contact_discovery_summary",
                    engagement_strategy_id=str(state["strategy_id"]),
                    engagement_contact_discovery_run_id=str(state["discovery_run_id"]),
                    workflow_execution_id=str(state["execution_id"]),
                    terminal_outcome="failed",
                    failure_stage="provider_initialization",
                    error_category=type(error).__name__,
                    total_duration_ms=int(
                        (perf_counter() - initialization_started) * 1000
                    ),
                    stage_outcomes={
                        "context": "not_reached",
                        "query_generation": "not_reached",
                        "source_discovery": "not_reached",
                        "fetching": "not_reached",
                        "extraction": "not_reached",
                        "grounding": "not_reached",
                        "deduplication": "not_reached",
                        "ranking": "not_reached",
                        "persistence": "not_reached",
                    },
                )
                raise
            contacts = await discovery.discover_contacts_for_strategy(
                state["strategy_id"],
                state["discovery_run_id"],
                execution_id=state["execution_id"],
            )
            return {"contact_count": len(contacts)}


def create_configured_engagement_contact_discovery_workflow(
    session_factory: async_sessionmaker[AsyncSession],
) -> EngagementContactDiscoveryWorkflow:
    return EngagementContactDiscoveryWorkflow(
        session_factory, create_configured_engagement_contact_discovery_service
    )
