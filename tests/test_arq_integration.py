"""Integration tests against a real Redis seeded with real arq jobs.

Skipped automatically unless ``QUEUECOCKPIT_TEST_REDIS_URL`` points at a reachable Redis.
Each test isolates itself in a dedicated queue/key namespace and cleans up afterwards.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from arq.connections import ArqRedis, RedisSettings, create_pool

from queuecockpit.adapters.arq_adapter import ArqAdapter
from queuecockpit.core.models import JobQuery, JobStatus
from tests.conftest import integration_redis_url

pytestmark = pytest.mark.integration


def _require_redis() -> str:
    url = integration_redis_url()
    if not url:
        pytest.skip("set QUEUECOCKPIT_TEST_REDIS_URL to run integration tests")
    return url


@pytest_asyncio.fixture
async def real_redis() -> AsyncIterator[ArqRedis]:
    url = _require_redis()
    queue = f"itest:{uuid.uuid4().hex}:queue"
    redis = await create_pool(RedisSettings.from_dsn(url), default_queue_name=queue)
    try:
        # fail fast if the server is configured but down
        await redis.ping()
    except Exception:
        await redis.aclose()
        pytest.skip("QUEUECOCKPIT_TEST_REDIS_URL is set but Redis is unreachable")
    try:
        yield redis
    finally:
        async for key in redis.scan_iter(match="itest:*"):
            await redis.delete(key)
        await redis.aclose()


@pytest_asyncio.fixture
async def real_adapter(real_redis: ArqRedis) -> ArqAdapter:
    queue_name = real_redis.default_queue_name
    return ArqAdapter(real_redis, queue_name=queue_name)


async def test_enqueue_then_listed_as_queued(
    real_adapter: ArqAdapter, real_redis: ArqRedis
) -> None:
    job = await real_redis.enqueue_job("integration_task", 1, 2, key="value")
    assert job is not None

    page = await real_adapter.list_jobs(JobQuery(page_size=100))
    ids = {item.job_id for item in page.items}
    assert str(job.job_id) in ids
    listed = next(item for item in page.items if item.job_id == str(job.job_id))
    assert listed.status is JobStatus.queued
    assert listed.function == "integration_task"


async def test_detail_round_trips_through_real_arq(
    real_adapter: ArqAdapter, real_redis: ArqRedis
) -> None:
    job = await real_redis.enqueue_job("with_args", "a", "b", count=3)
    assert job is not None
    detail = await real_adapter.get_job(str(job.job_id))
    assert detail is not None
    assert detail.function == "with_args"
    assert detail.arguments is not None
    assert detail.arguments.value == {"args": ["a", "b"], "kwargs": {"count": 3}}


async def test_abort_writes_to_real_abort_set(
    real_adapter: ArqAdapter, real_redis: ArqRedis
) -> None:
    job = await real_redis.enqueue_job("abortable")
    assert job is not None
    assert await real_adapter.abort_job(str(job.job_id)) is True


async def test_health_check_against_real_redis(real_adapter: ArqAdapter) -> None:
    health = await real_adapter.health_check()
    assert health.ok is True
    assert health.latency_ms is not None


async def test_from_url_constructs_a_working_adapter() -> None:
    url = _require_redis()
    adapter = await ArqAdapter.from_url(url)
    try:
        health = await adapter.health_check()
        assert health.ok is True
    finally:
        await adapter.close()
