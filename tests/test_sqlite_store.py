"""Tests for the SQLite history store."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio

from queuecockpit.core.models import JobQuery, JobSortField, JobStatus, JobSummary, SortOrder
from queuecockpit.persistence.sqlite_store import SqliteHistoryStore


@pytest_asyncio.fixture
async def store(tmp_path: object) -> AsyncIterator[SqliteHistoryStore]:
    db_path = f"{tmp_path}/history.sqlite"
    store = SqliteHistoryStore(db_path)
    await store.init()
    try:
        yield store
    finally:
        await store.close()


def _summary(job_id: str, status: JobStatus, **kwargs: object) -> JobSummary:
    return JobSummary(job_id=job_id, status=status, **kwargs)  # type: ignore[arg-type]


async def test_init_is_idempotent(store: SqliteHistoryStore) -> None:
    await store.init()  # second call is a no-op
    assert await store.get_job("anything") is None


async def test_record_and_fetch_job(store: SqliteHistoryStore) -> None:
    await store.record_snapshot([_summary("j1", JobStatus.queued, function="task")])
    job = await store.get_job("j1")
    assert job is not None
    assert job.function == "task"
    assert job.status is JobStatus.queued


async def test_dedupe_only_records_transitions(store: SqliteHistoryStore) -> None:
    s = _summary("j1", JobStatus.queued, function="task")
    assert await store.record_snapshot([s]) == 1  # first sighting -> 1 event
    assert await store.record_snapshot([s]) == 0  # unchanged -> no new event
    assert await store.record_snapshot([s]) == 0

    moved = _summary("j1", JobStatus.in_progress, function="task")
    assert await store.record_snapshot([moved]) == 1  # transition -> 1 event

    events = await store.get_job_history("j1")
    assert [e.status for e in events] == [JobStatus.queued, JobStatus.in_progress]


async def test_history_survives_key_expiry(store: SqliteHistoryStore) -> None:
    # The poller records a completed job...
    finished = datetime.now(UTC)
    await store.record_snapshot(
        [
            _summary(
                "expired-job",
                JobStatus.complete,
                function="report",
                success=True,
                finish_time=finished,
            )
        ]
    )
    # ...then arq's keys expire and the job vanishes from later snapshots entirely.
    await store.record_snapshot([_summary("other", JobStatus.queued, function="x")])

    # The completed job is still queryable from history.
    job = await store.get_job("expired-job")
    assert job is not None
    assert job.status is JobStatus.complete
    assert job.success is True


async def test_coalesce_preserves_known_fields(store: SqliteHistoryStore) -> None:
    await store.record_snapshot([_summary("j1", JobStatus.complete, function="task", success=True)])
    # A later, less-informative snapshot (e.g. unreadable) must not erase the function.
    await store.record_snapshot([_summary("j1", JobStatus.complete, payload_readable=False)])
    job = await store.get_job("j1")
    assert job is not None
    assert job.function == "task"
    assert job.success is True


async def test_get_history_filter_sort_paginate(store: SqliteHistoryStore) -> None:
    await store.record_snapshot(
        [
            _summary("a", JobStatus.queued, function="alpha"),
            _summary("b", JobStatus.queued, function="beta"),
            _summary("c", JobStatus.complete, function="alpha", success=True),
        ]
    )
    queued = await store.get_history(JobQuery(status=JobStatus.queued, page_size=50))
    assert queued.total == 2

    alpha = await store.get_history(JobQuery(function="alpha", page_size=50))
    assert alpha.total == 2

    by_function = await store.get_history(
        JobQuery(sort=JobSortField.function, order=SortOrder.asc, page_size=2)
    )
    assert [i.function for i in by_function.items] == ["alpha", "alpha"]
    assert by_function.total == 3
    assert by_function.pages == 2

    found = await store.get_history(JobQuery(search="bet", page_size=50))
    assert found.total == 1
    assert found.items[0].function == "beta"


async def test_throughput_counts_completions(store: SqliteHistoryStore) -> None:
    now = datetime.now(UTC)
    await store.record_snapshot(
        [
            _summary("ok", JobStatus.complete, function="t", success=True, finish_time=now),
            _summary("bad", JobStatus.complete, function="t", success=False, finish_time=now),
        ]
    )
    buckets = await store.get_throughput(window=timedelta(hours=1), buckets=12)
    assert sum(b.completed for b in buckets) == 1
    assert sum(b.failed for b in buckets) == 1


async def test_used_before_init_raises() -> None:
    fresh = SqliteHistoryStore(":memory:")
    from queuecockpit.core.errors import HistoryStoreError

    with pytest.raises(HistoryStoreError):
        await fresh.get_job("x")
