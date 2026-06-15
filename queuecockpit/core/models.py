"""Pydantic v2 domain models shared by every layer.

These are deliberately broker-neutral: an adapter maps its backend's representation onto
them, and the API/UI consume only these types. Payloads use a graceful-degradation shape
(:class:`Payload`) so a job whose args/kwargs/result cannot be deserialized is still fully
describable.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, computed_field


class JobStatus(StrEnum):
    """Lifecycle state of a job. Mirrors ``arq.jobs.JobStatus`` by value."""

    deferred = "deferred"
    queued = "queued"
    in_progress = "in_progress"
    complete = "complete"
    not_found = "not_found"


#: The states a healthy job moves through (``not_found`` is excluded from counts/filters).
ACTIVE_STATUSES: tuple[JobStatus, ...] = (
    JobStatus.deferred,
    JobStatus.queued,
    JobStatus.in_progress,
    JobStatus.complete,
)


class Payload(BaseModel):
    """A job payload fragment (args, kwargs or result) with degradation semantics.

    When ``readable`` is ``True``, ``value`` holds a JSON-safe representation. When the
    underlying bytes could not be deserialized, ``readable`` is ``False`` and ``reason``
    explains why (with an optional truncated ``raw_preview``). A payload is *never* dropped.
    """

    readable: bool = True
    value: Any = None
    reason: str | None = None
    raw_preview: str | None = None

    @classmethod
    def of(cls, value: Any) -> Payload:
        """Build a readable payload from a JSON-safe value."""
        return cls(readable=True, value=value)

    @classmethod
    def unreadable(cls, reason: str, *, raw_preview: str | None = None) -> Payload:
        """Build an unreadable payload carrying the failure reason."""
        return cls(readable=False, value=None, reason=reason, raw_preview=raw_preview)


class JobSummary(BaseModel):
    """Compact job representation used by the list/table view."""

    job_id: str
    status: JobStatus
    function: str | None = None
    queue_name: str | None = None
    job_try: int | None = None
    enqueue_time: datetime | None = None
    #: Scheduled execution time as epoch milliseconds (from the queue sorted-set score).
    score: int | None = None
    scheduled_at: datetime | None = None
    start_time: datetime | None = None
    finish_time: datetime | None = None
    #: For completed jobs: whether the run succeeded. ``None`` while unknown.
    success: bool | None = None
    #: Quick flag for the table so the UI can badge jobs with unreadable payloads.
    payload_readable: bool = True


class JobDetail(JobSummary):
    """Full job representation used by the detail drawer."""

    #: Call arguments as a single payload whose readable value is
    #: ``{"args": [...], "kwargs": {...}}``. Args and kwargs share one readability flag
    #: because arq serializes them together in one blob.
    arguments: Payload | None = None
    result: Payload | None = None
    #: Rendered error string when a completed job failed.
    error: str | None = None
    execution_ms: float | None = None
    enqueue_to_start_ms: float | None = None


class StatusCounts(BaseModel):
    """Job counts per active status."""

    deferred: int = 0
    queued: int = 0
    in_progress: int = 0
    complete: int = 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total(self) -> int:
        return self.deferred + self.queued + self.in_progress + self.complete


class ThroughputBucket(BaseModel):
    """A time bucket of completed/failed jobs for the throughput sparkline."""

    start: datetime
    end: datetime
    completed: int = 0
    failed: int = 0


class QueueStats(BaseModel):
    """Aggregate dashboard statistics."""

    counts: StatusCounts = Field(default_factory=StatusCounts)
    throughput: list[ThroughputBucket] = Field(default_factory=list)
    generated_at: datetime


class JobSortField(StrEnum):
    """Sortable columns for the job list."""

    enqueue_time = "enqueue_time"
    scheduled_at = "scheduled_at"
    finish_time = "finish_time"
    function = "function"
    status = "status"
    job_id = "job_id"


class SortOrder(StrEnum):
    asc = "asc"
    desc = "desc"


class JobQuery(BaseModel):
    """Validated filter/sort/pagination parameters for listing jobs."""

    status: JobStatus | None = None
    function: str | None = None
    search: str | None = None
    sort: JobSortField = JobSortField.enqueue_time
    order: SortOrder = SortOrder.desc
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=1000)


class PaginatedJobs(BaseModel):
    """A page of jobs plus pagination metadata."""

    items: list[JobSummary]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pages(self) -> int:
        if self.page_size <= 0:
            return 0
        return (self.total + self.page_size - 1) // self.page_size


class HealthStatus(BaseModel):
    """Result of a backend health check."""

    ok: bool
    adapter: str
    backend: str
    queue_name: str | None = None
    latency_ms: float | None = None
    detail: str | None = None


class JobEvent(BaseModel):
    """A recorded status transition for a job (history audit trail)."""

    job_id: str
    status: JobStatus
    function: str | None = None
    success: bool | None = None
    finish_time: datetime | None = None
    observed_at: datetime
