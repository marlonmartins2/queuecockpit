"""Core domain: models, the QueueAdapter protocol, typed errors, logging and config."""

from __future__ import annotations

from queuecockpit.core.adapter import QueueAdapter
from queuecockpit.core.config import CockpitSettings
from queuecockpit.core.errors import (
    AbortNotPossibleError,
    AdapterConnectionError,
    AdapterError,
    HistoryStoreError,
    JobActionError,
    JobNotFoundError,
    PayloadDeserializationError,
    QueueCockpitError,
    RetryNotPossibleError,
)
from queuecockpit.core.logging import (
    configure_logging,
    correlation_context,
    get_correlation_id,
    get_logger,
    new_correlation_id,
)
from queuecockpit.core.models import (
    ACTIVE_STATUSES,
    HealthStatus,
    JobDetail,
    JobEvent,
    JobQuery,
    JobSortField,
    JobStatus,
    JobSummary,
    PaginatedJobs,
    Payload,
    QueueStats,
    SortOrder,
    StatusCounts,
    ThroughputBucket,
)

__all__ = [
    "ACTIVE_STATUSES",
    "AbortNotPossibleError",
    "AdapterConnectionError",
    "AdapterError",
    "CockpitSettings",
    "HealthStatus",
    "HistoryStoreError",
    "JobActionError",
    "JobDetail",
    "JobEvent",
    "JobNotFoundError",
    "JobQuery",
    "JobSortField",
    "JobStatus",
    "JobSummary",
    "PaginatedJobs",
    "Payload",
    "PayloadDeserializationError",
    "QueueAdapter",
    "QueueCockpitError",
    "QueueStats",
    "RetryNotPossibleError",
    "SortOrder",
    "StatusCounts",
    "ThroughputBucket",
    "configure_logging",
    "correlation_context",
    "get_correlation_id",
    "get_logger",
    "new_correlation_id",
]
