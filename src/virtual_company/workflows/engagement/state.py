"""Identifiers and result carried by the Engagement Strategy graph."""

from typing import NotRequired, TypedDict
from uuid import UUID


class EngagementStrategyState(TypedDict):
    run_id: UUID
    execution_id: UUID
    target_id: NotRequired[UUID]
    strategy_count: NotRequired[int]
