"""Tests for the snapshot poller."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from arq.connections import ArqRedis

from queuecockpit.adapters.arq_adapter import ArqAdapter
from queuecockpit.core.models import JobQuery, JobStatus, JobSummary
from queuecockpit.persistence.poller import SnapshotPoller
from queuecockpit.persistence.sqlite_store import SqliteHistoryStore
from tests import arq_factories as f


class _StubAdapter:
    """Minimal adapter exposing only what the poller needs."""

    name = "stub"

    def __init__(
        self,
        jobs: list[JobSummary],
        *,
        fail: bool = False,
        on_snapshot: Callable[[], None] | None = None,
    ) -> None:
        self._jobs = jobs
        self._fail = fail
        self._on_snapshot = on_snapshot
        self.calls = 0

    async def snapshot(self) -> list[JobSummary]:
        self.calls += 1
        if self._on_snapshot is not None:
            self._on_snapshot()
        if self._fail:
            raise RuntimeError("boom")
        return self._jobs


def _summary(job_id: str, status: JobStatus, **kwargs: object) -> JobSummary:
    return JobSummary(job_id=job_id, status=status, **kwargs)  # type: ignore[arg-type]


async def test_run_once_records_and_dedupes() -> None:
    store = SqliteHistoryStore(":memory:")
    await store.init()
    adapter = _StubAdapter([_summary("a", JobStatus.complete, function="t", success=True)])
    poller = SnapshotPoller(adapter, store, interval=1)  # type: ignore[arg-type]

    assert await poller.run_once() == 1
    assert await poller.run_once() == 0  # unchanged -> deduped
    job = await store.get_job("a")
    assert job is not None
    await store.close()


async def test_run_once_survives_adapter_failure() -> None:
    store = SqliteHistoryStore(":memory:")
    await store.init()
    adapter = _StubAdapter([], fail=True)
    poller = SnapshotPoller(adapter, store, interval=1)  # type: ignore[arg-type]

    assert await poller.run_once() == 0  # failure swallowed, loop would continue
    await store.close()


async def test_loop_runs_until_stopped() -> None:
    store = SqliteHistoryStore(":memory:")
    await store.init()
    seen = asyncio.Event()
    adapter = _StubAdapter([_summary("j1", JobStatus.queued, function="t")], on_snapshot=seen.set)
    poller = SnapshotPoller(adapter, store, interval=0.01)  # type: ignore[arg-type]

    poller.start()
    assert poller.running
    await asyncio.wait_for(seen.wait(), timeout=2)
    await poller.stop()

    assert not poller.running
    assert adapter.calls >= 1
    assert await store.get_job("j1") is not None
    await store.close()


async def test_poller_with_real_adapter(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_queued(arq_redis, "alpha")
    await f.make_complete(arq_redis, "beta", success=True)
    store = SqliteHistoryStore(":memory:")
    await store.init()
    poller = SnapshotPoller(adapter, store, interval=1)

    recorded = await poller.run_once()
    assert recorded == 2
    history = await store.get_history(JobQuery(page_size=100))
    functions = {item.function for item in history.items}
    assert functions == {"alpha", "beta"}
    await store.close()
