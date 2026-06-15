"""The broker-agnostic queue adapter contract.

Every layer above the adapters (API, poller, UI) depends only on this :class:`QueueAdapter`
protocol — never on ``arq`` or ``redis`` directly. Adding a broker means implementing this
protocol; see ``adapters/arq_adapter.py`` for the reference implementation and
``adapters/taskiq_adapter.py`` for the planned extension point.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Protocol, runtime_checkable

from queuecockpit.core.models import (
    HealthStatus,
    JobDetail,
    JobQuery,
    JobSummary,
    PaginatedJobs,
    QueueStats,
)


@runtime_checkable
class QueueAdapter(Protocol):
    """Read/act interface over a task-queue backend.

    Implementations must be safe against bad data: a single undeserializable job must
    never raise out of these methods, and backend connectivity failures should surface as
    :class:`~queuecockpit.core.errors.AdapterConnectionError` after retries.
    """

    @property
    def name(self) -> str:
        """Stable adapter identifier, e.g. ``"arq"``."""
        ...

    async def health_check(self) -> HealthStatus:
        """Ping the backend and report reachability and latency."""
        ...

    async def list_jobs(self, query: JobQuery) -> PaginatedJobs:
        """Return a filtered, sorted, paginated page of jobs."""
        ...

    async def get_job(self, job_id: str) -> JobDetail | None:
        """Return full detail for a job, or ``None`` if it is unknown to the backend."""
        ...

    async def abort_job(self, job_id: str) -> bool:
        """Request cancellation of a job. Returns ``True`` if the request was registered."""
        ...

    async def retry_job(self, job_id: str) -> str:
        """Re-enqueue a job and return the resulting job id."""
        ...

    async def get_stats(
        self,
        *,
        window: timedelta | None = None,
        buckets: int = 48,
    ) -> QueueStats:
        """Return status counts and a throughput timeline over ``window``."""
        ...

    async def snapshot(self) -> list[JobSummary]:
        """Return a lightweight view of all currently-known jobs (used by the poller)."""
        ...

    async def close(self) -> None:
        """Release backend connections."""
        ...
