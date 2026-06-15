"""The QueueAdapter protocol should accept a structurally-conforming implementation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from queuecockpit.core.adapter import QueueAdapter
from queuecockpit.core.models import (
    HealthStatus,
    JobDetail,
    JobQuery,
    JobSummary,
    PaginatedJobs,
    QueueStats,
)


class _DummyAdapter:
    @property
    def name(self) -> str:
        return "dummy"

    async def health_check(self) -> HealthStatus:
        return HealthStatus(ok=True, adapter="dummy", backend="memory")

    async def list_jobs(self, query: JobQuery) -> PaginatedJobs:
        return PaginatedJobs(items=[], total=0, page=query.page, page_size=query.page_size)

    async def get_job(self, job_id: str) -> JobDetail | None:
        return None

    async def abort_job(self, job_id: str) -> bool:
        return False

    async def retry_job(self, job_id: str) -> str:
        return job_id

    async def get_stats(self, *, window: timedelta | None = None, buckets: int = 48) -> QueueStats:
        return QueueStats(generated_at=datetime.now(UTC))

    async def snapshot(self) -> list[JobSummary]:
        return []

    async def close(self) -> None:
        return None


def test_dummy_satisfies_protocol_at_runtime() -> None:
    adapter = _DummyAdapter()
    assert isinstance(adapter, QueueAdapter)


def test_dummy_is_usable_as_typed_adapter() -> None:
    adapter: QueueAdapter = _DummyAdapter()
    assert adapter.name == "dummy"
