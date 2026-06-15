"""API tests using httpx against the ASGI app with a fakeredis-backed adapter."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import fakeredis
import pytest_asyncio
from arq.connections import ArqRedis
from arq.constants import default_queue_name
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from queuecockpit.adapters.arq_adapter import ArqAdapter
from queuecockpit.api.app import create_app, mount_cockpit
from queuecockpit.api.cockpit import Cockpit
from queuecockpit.persistence.sqlite_store import SqliteHistoryStore
from tests import arq_factories as f


@dataclass
class _Backend:
    fake: fakeredis.FakeAsyncRedis
    redis: ArqRedis
    adapter: ArqAdapter
    store: SqliteHistoryStore


def _make_backend() -> _Backend:
    fake = fakeredis.FakeAsyncRedis()
    redis = ArqRedis(pool_or_conn=fake.connection_pool, default_queue_name=default_queue_name)
    return _Backend(
        fake=fake, redis=redis, adapter=ArqAdapter(redis), store=SqliteHistoryStore(":memory:")
    )


async def _teardown(backend: _Backend, cockpit: Cockpit) -> None:
    await cockpit.shutdown()
    await backend.store.close()
    await backend.redis.aclose()
    await backend.fake.aclose()


@dataclass
class _Api:
    client: AsyncClient
    backend: _Backend
    cockpit: Cockpit


@pytest_asyncio.fixture
async def api() -> AsyncIterator[_Api]:
    backend = _make_backend()
    app = create_app(
        adapter=backend.adapter,
        store=backend.store,
        poll_interval_seconds=3600.0,
        json_logs=False,
    )
    cockpit: Cockpit = app.state.queuecockpit
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield _Api(client=client, backend=backend, cockpit=cockpit)
    await _teardown(backend, cockpit)


async def test_health(api: _Api) -> None:
    resp = await api.client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["adapter"] == "arq"
    assert "x-request-id" in resp.headers


async def test_list_jobs_endpoint(api: _Api) -> None:
    await f.make_queued(api.backend.redis, "send_email")
    await f.make_complete(api.backend.redis, "done")
    resp = await api.client.get("/api/jobs", params={"page_size": 100})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    functions = {item["function"] for item in body["items"]}
    assert functions == {"send_email", "done"}


async def test_list_jobs_filter_by_status(api: _Api) -> None:
    await f.make_queued(api.backend.redis, "a")
    await f.make_complete(api.backend.redis, "b")
    resp = await api.client.get("/api/jobs", params={"status": "queued", "page_size": 100})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert {i["status"] for i in items} == {"queued"}


async def test_get_job_detail(api: _Api) -> None:
    job_id = await f.make_complete(
        api.backend.redis, "billing", success=True, result={"ok": 1}, args=(1,)
    )
    resp = await api.client.get(f"/api/jobs/{job_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["function"] == "billing"
    assert body["arguments"]["value"] == {"args": [1], "kwargs": {}}
    assert body["result"]["value"] == {"ok": 1}


async def test_get_job_404(api: _Api) -> None:
    resp = await api.client.get("/api/jobs/missing")
    assert resp.status_code == 404
    assert resp.json()["detail"]


async def test_abort_endpoint(api: _Api) -> None:
    job_id = await f.make_in_progress(api.backend.redis, "long")
    resp = await api.client.post(f"/api/jobs/{job_id}/abort")
    assert resp.status_code == 200
    assert resp.json() == {"job_id": job_id, "aborted": True}


async def test_abort_unknown_maps_to_404(api: _Api) -> None:
    resp = await api.client.post("/api/jobs/nope/abort")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"] == "JobNotFoundError"
    assert body["correlation_id"]


async def test_retry_endpoint(api: _Api) -> None:
    job_id = await f.make_complete(api.backend.redis, "report", args=("q1",))
    resp = await api.client.post(f"/api/jobs/{job_id}/retry")
    assert resp.status_code == 200
    new_id = resp.json()["new_job_id"]
    assert new_id and new_id != job_id


async def test_retry_unreadable_maps_to_409(api: _Api) -> None:
    await f.make_unreadable_complete(api.backend.redis, "bad")
    resp = await api.client.post("/api/jobs/bad/retry")
    assert resp.status_code == 409
    assert resp.json()["error"] == "RetryNotPossibleError"


async def test_stats_endpoint(api: _Api) -> None:
    await f.make_queued(api.backend.redis, "q1")
    await f.make_complete(api.backend.redis, "c1", success=True)
    resp = await api.client.get("/api/stats", params={"window_hours": 1, "buckets": 12})
    assert resp.status_code == 200
    body = resp.json()
    assert body["counts"]["queued"] == 1
    assert body["counts"]["complete"] == 1
    assert "throughput" in body


async def test_history_endpoint(api: _Api) -> None:
    job_id = await f.make_queued(api.backend.redis, "h1")
    await api.cockpit.start()
    assert api.cockpit.poller is not None
    await api.cockpit.poller.run_once()  # record a snapshot deterministically

    resp = await api.client.get("/api/history", params={"page_size": 100})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert any(item["function"] == "h1" for item in body["items"])

    events = await api.client.get(f"/api/jobs/{job_id}/history")
    assert events.status_code == 200
    assert events.json()[0]["status"] == "queued"


async def test_root_serves_placeholder(api: _Api) -> None:
    resp = await api.client.get("/")
    assert resp.status_code == 200
    assert "queuecockpit" in resp.text


async def test_history_disabled_returns_404() -> None:
    backend = _make_backend()
    app = create_app(adapter=backend.adapter, history_enabled=False, json_logs=False)
    cockpit: Cockpit = app.state.queuecockpit
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/history")
        assert resp.status_code == 404
    await cockpit.shutdown()
    await backend.redis.aclose()
    await backend.fake.aclose()


async def test_mount_into_existing_app() -> None:
    backend = _make_backend()
    parent = FastAPI()

    @parent.get("/ping")
    async def ping() -> dict[str, bool]:
        return {"pong": True}

    sub = mount_cockpit(
        parent,
        "/cockpit",
        adapter=backend.adapter,
        store=backend.store,
        poll_interval_seconds=3600.0,
    )
    cockpit: Cockpit = sub.state.queuecockpit

    transport = ASGITransport(app=parent)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/ping")).json() == {"pong": True}

        health = await client.get("/cockpit/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True

        root = await client.get("/cockpit/")
        assert root.status_code == 200
        assert "queuecockpit" in root.text

    await _teardown(backend, cockpit)
