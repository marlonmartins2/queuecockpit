"""Helpers that seed realistic arq state into a Redis (real or fake).

These mirror exactly what an arq worker writes so the adapter is exercised against the
real serialization format rather than a mock.
"""

from __future__ import annotations

import time
from typing import Any

from arq.connections import ArqRedis
from arq.constants import (
    default_queue_name,
    in_progress_key_prefix,
    job_key_prefix,
    result_key_prefix,
)
from arq.jobs import serialize_result


def _now_ms() -> int:
    return int(time.time() * 1000)


async def make_queued(redis: ArqRedis, function: str = "task", *args: Any, **kwargs: Any) -> str:
    job = await redis.enqueue_job(function, *args, **kwargs)
    assert job is not None
    return str(job.job_id)


async def make_deferred(
    redis: ArqRedis, function: str = "later_task", defer_by: float = 3600
) -> str:
    job = await redis.enqueue_job(function, _defer_by=defer_by)
    assert job is not None
    return str(job.job_id)


async def make_in_progress(redis: ArqRedis, function: str = "running_task") -> str:
    job = await redis.enqueue_job(function)
    assert job is not None
    job_id = str(job.job_id)
    await redis.zrem(default_queue_name, job_id)
    await redis.set(f"{in_progress_key_prefix}{job_id}", b"worker-1")
    return job_id


async def make_complete(
    redis: ArqRedis,
    function: str = "done_task",
    *,
    success: bool = True,
    result: Any = "ok",
    args: tuple[Any, ...] = (),
    kwargs: dict[str, Any] | None = None,
    finished_offset_ms: int = 0,
) -> str:
    kwargs = kwargs or {}
    job = await redis.enqueue_job(function, *args, **kwargs)
    assert job is not None
    job_id = str(job.job_id)
    # arq removes the queue entry and job key on completion, then writes the result key.
    await redis.zrem(default_queue_name, job_id)
    await redis.delete(f"{job_key_prefix}{job_id}")
    now = _now_ms() - finished_offset_ms
    blob = serialize_result(
        function=function,
        args=tuple(args),
        kwargs=kwargs,
        job_try=1,
        enqueue_time_ms=now - 2000,
        success=success,
        result=result,
        start_ms=now - 500,
        finished_ms=now,
        ref=f"{function}:{job_id}",
        queue_name=default_queue_name,
        job_id=job_id,
    )
    assert blob is not None
    await redis.set(f"{result_key_prefix}{job_id}", blob)
    return job_id


async def make_unreadable_complete(redis: ArqRedis, job_id: str = "unreadable-complete") -> str:
    """A completed job whose result bytes cannot be deserialized."""
    await redis.set(f"{result_key_prefix}{job_id}", b"\x80\x04not-a-valid-pickle\xff\xfe")
    return job_id


async def make_unreadable_queued(redis: ArqRedis, job_id: str = "unreadable-queued") -> str:
    """A queued job whose definition bytes cannot be deserialized."""
    await redis.set(f"{job_key_prefix}{job_id}", b"definitely-not-pickle")
    await redis.zadd(default_queue_name, {job_id: _now_ms()})
    return job_id
