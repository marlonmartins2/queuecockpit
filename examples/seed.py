"""Enqueue a mix of demo jobs so the dashboard has something interesting to show.

Run it with::

    python -m examples.seed
"""

from __future__ import annotations

import asyncio
import os

from arq.connections import RedisSettings, create_pool

from examples.worker import CustomThing

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


async def main() -> None:
    redis = await create_pool(RedisSettings.from_dsn(REDIS_URL))

    # A burst of quick jobs (these complete almost immediately).
    for index in range(5):
        await redis.enqueue_job("quick_task", f"user-{index}")

    # Long-running jobs: visible as "running" and abortable from the dashboard.
    await redis.enqueue_job("slow_task", 30)
    await redis.enqueue_job("slow_task", 60)

    # A job that fails, to populate error results.
    await redis.enqueue_job("failing_task")

    # A deferred job (scheduled an hour out) — shows up as "deferred".
    await redis.enqueue_job("scheduled_task", "weekly report", _defer_by=3600)

    # Completes with a custom object as its result -> unreadable *result* in the dashboard.
    await redis.enqueue_job("custom_payload_task", "opaque-result")

    # A deferred job carrying a custom object as an *argument* -> unreadable *args*.
    # It is deferred far out so it never actually runs during the demo.
    await redis.enqueue_job(
        "scheduled_task",
        CustomThing("opaque-arg", {"secret": 42}),
        _defer_by=7200,
    )

    print("Seeded demo jobs. Open the dashboard to explore them.")
    await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
