"""The history-store contract.

The poller writes snapshots here and the API reads history from here, so historical data
survives the ~1 day expiry of arq's Redis keys. SQLite is the v0.1 implementation
(:mod:`queuecockpit.persistence.sqlite_store`); the interface keeps Postgres (or anything
else) a drop-in replacement.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Protocol, runtime_checkable

from queuecockpit.core.models import (
    JobEvent,
    JobQuery,
    JobSummary,
    PaginatedJobs,
    ThroughputBucket,
)


@runtime_checkable
class HistoryStore(Protocol):
    """Durable storage for job snapshots and status-transition history."""

    async def init(self) -> None:
        """Create schema / open resources. Idempotent."""
        ...

    async def close(self) -> None:
        """Release resources."""
        ...

    async def record_snapshot(self, jobs: list[JobSummary]) -> int:
        """Persist a snapshot, deduping unchanged jobs. Returns the number of new events."""
        ...

    async def get_history(self, query: JobQuery) -> PaginatedJobs:
        """Return a filtered, sorted, paginated page of historically-known jobs."""
        ...

    async def get_job(self, job_id: str) -> JobSummary | None:
        """Return the last-known state of a job, or ``None`` if never recorded."""
        ...

    async def get_job_history(self, job_id: str) -> list[JobEvent]:
        """Return the recorded status transitions for a job, oldest first."""
        ...

    async def get_throughput(
        self,
        *,
        window: timedelta | None = None,
        buckets: int = 48,
    ) -> list[ThroughputBucket]:
        """Return a completed/failed throughput timeline from recorded completions."""
        ...
