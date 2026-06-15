"""Unit tests for the Arq adapter, backed by fakeredis."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from arq.connections import ArqRedis
from arq.constants import abort_jobs_ss, default_queue_name

from queuecockpit.adapters.arq_adapter import ArqAdapter
from queuecockpit.core.errors import (
    AdapterConnectionError,
    JobNotFoundError,
    RetryNotPossibleError,
)
from queuecockpit.core.models import JobQuery, JobSortField, JobStatus, SortOrder
from tests import arq_factories as f


async def test_health_check_ok(adapter: ArqAdapter) -> None:
    health = await adapter.health_check()
    assert health.ok is True
    assert health.adapter == "arq"
    assert health.backend == "redis"
    assert health.latency_ms is not None


async def test_list_jobs_covers_four_states(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_queued(arq_redis, "send_email")
    await f.make_deferred(arq_redis, "later")
    await f.make_in_progress(arq_redis, "running")
    await f.make_complete(arq_redis, "done")

    page = await adapter.list_jobs(JobQuery(page_size=100))
    by_status = {item.status for item in page.items}
    assert by_status == {
        JobStatus.queued,
        JobStatus.deferred,
        JobStatus.in_progress,
        JobStatus.complete,
    }
    assert page.total == 4


async def test_filter_by_status_and_function(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_queued(arq_redis, "alpha")
    await f.make_queued(arq_redis, "beta")
    await f.make_complete(arq_redis, "alpha")

    only_queued = await adapter.list_jobs(JobQuery(status=JobStatus.queued, page_size=100))
    assert {i.status for i in only_queued.items} == {JobStatus.queued}
    assert only_queued.total == 2

    only_alpha = await adapter.list_jobs(JobQuery(function="alpha", page_size=100))
    assert all(i.function == "alpha" for i in only_alpha.items)
    assert only_alpha.total == 2


async def test_search_matches_function_and_id(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_queued(arq_redis, "process_payment")
    await f.make_queued(arq_redis, "send_email")

    found = await adapter.list_jobs(JobQuery(search="payment", page_size=100))
    assert found.total == 1
    assert found.items[0].function == "process_payment"


async def test_sorting_and_pagination(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    for name in ("c_task", "a_task", "b_task"):
        await f.make_queued(arq_redis, name)

    asc = await adapter.list_jobs(
        JobQuery(sort=JobSortField.function, order=SortOrder.asc, page_size=2)
    )
    assert [i.function for i in asc.items] == ["a_task", "b_task"]
    assert asc.total == 3
    assert asc.pages == 2

    page2 = await adapter.list_jobs(
        JobQuery(sort=JobSortField.function, order=SortOrder.asc, page=2, page_size=2)
    )
    assert [i.function for i in page2.items] == ["c_task"]


async def test_get_job_complete_success(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    job_id = await f.make_complete(
        arq_redis, "billing", success=True, result={"charged": 42}, args=(1,), kwargs={"x": "y"}
    )
    detail = await adapter.get_job(job_id)
    assert detail is not None
    assert detail.status is JobStatus.complete
    assert detail.function == "billing"
    assert detail.success is True
    assert detail.error is None
    assert detail.arguments is not None
    assert detail.arguments.readable is True
    assert detail.arguments.value == {"args": [1], "kwargs": {"x": "y"}}
    assert detail.result is not None
    assert detail.result.value == {"charged": 42}
    assert detail.execution_ms is not None and detail.execution_ms >= 0


async def test_get_job_complete_failure_sets_error(
    adapter: ArqAdapter, arq_redis: ArqRedis
) -> None:
    job_id = await f.make_complete(arq_redis, "flaky", success=False, result=ValueError("boom"))
    detail = await adapter.get_job(job_id)
    assert detail is not None
    assert detail.success is False
    assert detail.error is not None
    assert "ValueError" in detail.error
    assert "boom" in detail.error


async def test_get_job_queued_has_no_result(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    job_id = await f.make_queued(arq_redis, "pending", "arg0")
    detail = await adapter.get_job(job_id)
    assert detail is not None
    assert detail.status is JobStatus.queued
    assert detail.result is None
    assert detail.arguments is not None
    assert detail.arguments.value == {"args": ["arg0"], "kwargs": {}}


async def test_get_job_missing_returns_none(adapter: ArqAdapter) -> None:
    assert await adapter.get_job("does-not-exist") is None


async def test_graceful_degradation_in_list(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_unreadable_complete(arq_redis, "bad-complete")
    await f.make_unreadable_queued(arq_redis, "bad-queued")
    await f.make_queued(arq_redis, "good")

    page = await adapter.list_jobs(JobQuery(page_size=100))
    assert page.total == 3  # nothing disappeared
    unreadable = {i.job_id: i for i in page.items if not i.payload_readable}
    assert set(unreadable) == {"bad-complete", "bad-queued"}
    # status is still derived from key presence even when the payload is unreadable
    assert unreadable["bad-complete"].status is JobStatus.complete
    assert unreadable["bad-queued"].status is JobStatus.queued
    assert unreadable["bad-queued"].scheduled_at is not None


async def test_graceful_degradation_in_detail(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_unreadable_complete(arq_redis, "bad-complete")
    detail = await adapter.get_job("bad-complete")
    assert detail is not None
    assert detail.status is JobStatus.complete
    assert detail.payload_readable is False
    assert detail.result is not None
    assert detail.result.readable is False
    assert detail.result.reason is not None
    assert detail.result.raw_preview is not None


async def test_abort_known_job(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    job_id = await f.make_in_progress(arq_redis, "long_running")
    assert await adapter.abort_job(job_id) is True
    aborted = await arq_redis.zrange(abort_jobs_ss, 0, -1)
    assert job_id.encode() in aborted or job_id in [
        m.decode() if isinstance(m, bytes) else m for m in aborted
    ]


async def test_abort_unknown_job_raises(adapter: ArqAdapter) -> None:
    with pytest.raises(JobNotFoundError):
        await adapter.abort_job("nope")


async def test_retry_reenqueues_with_new_id(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    job_id = await f.make_complete(arq_redis, "report", args=("q1",), kwargs={"fmt": "pdf"})
    new_id = await adapter.retry_job(job_id)
    assert new_id != job_id
    members = [
        m.decode() if isinstance(m, bytes) else m
        for m in await arq_redis.zrange(default_queue_name, 0, -1)
    ]
    assert new_id in members
    # the re-enqueued job carries the original call signature
    detail = await adapter.get_job(new_id)
    assert detail is not None
    assert detail.function == "report"
    assert detail.arguments is not None
    assert detail.arguments.value == {"args": ["q1"], "kwargs": {"fmt": "pdf"}}


async def test_retry_unreadable_raises(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_unreadable_complete(arq_redis, "bad")
    with pytest.raises(RetryNotPossibleError):
        await adapter.retry_job("bad")


async def test_retry_missing_raises(adapter: ArqAdapter) -> None:
    with pytest.raises(JobNotFoundError):
        await adapter.retry_job("ghost")


async def test_stats_counts_and_throughput(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_queued(arq_redis, "q1")
    await f.make_queued(arq_redis, "q2")
    await f.make_in_progress(arq_redis, "r1")
    await f.make_complete(arq_redis, "c1", success=True)
    await f.make_complete(arq_redis, "c2", success=False, result=RuntimeError("x"))

    stats = await adapter.get_stats(window=timedelta(hours=1), buckets=12)
    assert stats.counts.queued == 2
    assert stats.counts.in_progress == 1
    assert stats.counts.complete == 2
    assert stats.counts.total == 5
    completed = sum(b.completed for b in stats.throughput)
    failed = sum(b.failed for b in stats.throughput)
    assert completed == 1
    assert failed == 1


async def test_custom_json_deserializer() -> None:
    import fakeredis

    fake = fakeredis.FakeAsyncRedis()

    def json_serializer(data: dict[str, Any]) -> bytes:
        return json.dumps(data, default=str).encode()

    def json_deserializer(blob: bytes) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(blob)
        return result

    json_redis = ArqRedis(
        pool_or_conn=fake.connection_pool,
        job_serializer=json_serializer,
        default_queue_name=default_queue_name,
    )
    job = await json_redis.enqueue_job("json_task", 1, 2, flag=True)
    assert job is not None
    adapter = ArqAdapter(json_redis, deserializer=json_deserializer)

    detail = await adapter.get_job(str(job.job_id))
    assert detail is not None
    assert detail.function == "json_task"
    assert detail.arguments is not None
    assert detail.arguments.value == {"args": [1, 2], "kwargs": {"flag": True}}
    await json_redis.aclose()
    await fake.aclose()


async def test_connection_error_surfaces_as_adapter_error(
    arq_redis: ArqRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError

    adapter = ArqAdapter(arq_redis, retry_attempts=2, retry_base_delay=0.0)

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise RedisConnectionError("connection refused")

    monkeypatch.setattr(arq_redis, "zrange", boom)
    with pytest.raises(AdapterConnectionError):
        await adapter.list_jobs(JobQuery())

    health = await adapter.health_check()  # ping still works -> stays ok
    assert health.ok is True


async def test_snapshot_returns_all_jobs(adapter: ArqAdapter, arq_redis: ArqRedis) -> None:
    await f.make_queued(arq_redis, "a")
    await f.make_complete(arq_redis, "b")
    snapshot = await adapter.snapshot()
    assert {s.function for s in snapshot if s.function} == {"a", "b"}
    assert len(snapshot) == 2
