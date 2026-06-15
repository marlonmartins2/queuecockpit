"""A minimal arq worker with a variety of task shapes, for demoing the dashboard.

Run it with::

    arq examples.worker.WorkerSettings

It exposes a fast task, a slow (abortable) task, a failing task, a scheduled task, and a
task that returns a *custom object*. The dashboard process does not import this module, so
that object cannot be deserialized there — which is exactly the "graceful degradation" case
queuecockpit is built to handle: the job still appears with its readable metadata.
"""

from __future__ import annotations

import asyncio
import os
import random
from typing import Any, ClassVar

from arq.connections import RedisSettings

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


class CustomThing:
    """A class that only exists inside the worker process (not the dashboard)."""

    def __init__(self, label: str, payload: dict[str, Any]) -> None:
        self.label = label
        self.payload = payload

    def __repr__(self) -> str:
        return f"CustomThing(label={self.label!r})"


async def quick_task(ctx: dict[str, Any], name: str) -> str:
    """A fast task that completes almost immediately."""
    await asyncio.sleep(0.1)
    return f"hello, {name}"


async def slow_task(ctx: dict[str, Any], seconds: int = 10) -> dict[str, Any]:
    """A long-running task — useful for seeing the 'running' state and aborting it."""
    await asyncio.sleep(seconds)
    return {"slept_for": seconds}


async def failing_task(ctx: dict[str, Any]) -> None:
    """A task that always raises, to populate failed results."""
    raise RuntimeError("intentional failure for the queuecockpit demo")


async def scheduled_task(ctx: dict[str, Any], note: str) -> str:
    """A task meant to be enqueued with a delay, so it shows up as 'deferred'."""
    return f"scheduled: {note}"


async def custom_payload_task(ctx: dict[str, Any], label: str) -> CustomThing:
    """Returns a custom object, exercising graceful degradation on the result payload."""
    await asyncio.sleep(0.2)
    return CustomThing(label=label, payload={"value": random.randint(1, 100)})


class WorkerSettings:
    """arq worker configuration."""

    functions: ClassVar[list[Any]] = [
        quick_task,
        slow_task,
        failing_task,
        scheduled_task,
        custom_payload_task,
    ]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
    allow_abort_jobs = True
    max_jobs = 10
    keep_result = 3600
