"""Lifecycle status values for Research runs."""

from enum import StrEnum


class ResearchRunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
