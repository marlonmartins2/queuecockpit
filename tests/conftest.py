"""Shared pytest fixtures and helpers."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import fakeredis
import pytest
import pytest_asyncio
from arq.connections import ArqRedis
from arq.constants import default_queue_name

from queuecockpit.adapters.arq_adapter import ArqAdapter


@pytest_asyncio.fixture
async def arq_redis() -> AsyncIterator[ArqRedis]:
    """An ArqRedis backed by an isolated in-memory fakeredis server."""
    server = fakeredis.FakeServer()
    fake = fakeredis.FakeAsyncRedis(server=server)
    redis = ArqRedis(pool_or_conn=fake.connection_pool, default_queue_name=default_queue_name)
    try:
        yield redis
    finally:
        await redis.aclose()
        await fake.aclose()


@pytest.fixture
def adapter(arq_redis: ArqRedis) -> ArqAdapter:
    return ArqAdapter(arq_redis, retry_attempts=2, retry_base_delay=0.0)


def integration_redis_url() -> str | None:
    """Return a real Redis URL for integration tests, or ``None`` to skip them."""
    return os.environ.get("QUEUECOCKPIT_TEST_REDIS_URL")
