"""SQLite-backed :class:`HistoryStore` (via aiosqlite).

Two tables back the history:

* ``jobs`` — one row per job id, upserted to the latest known state. Because we ``COALESCE``
  newly-observed fields over existing ones, a job's function/result/timestamps persist even
  after arq deletes its Redis keys. This is what lets the dashboard show jobs that arq itself
  has already forgotten.
* ``job_events`` — an append-only transition log. A row is written only when a job's status
  changes (dedupe), giving a compact audit trail and an accurate throughput timeline.

Timestamps are stored as epoch milliseconds for reliable range/bucket queries.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import aiosqlite

from queuecockpit.core.errors import HistoryStoreError
from queuecockpit.core.logging import get_logger
from queuecockpit.core.models import (
    JobEvent,
    JobQuery,
    JobSortField,
    JobStatus,
    JobSummary,
    PaginatedJobs,
    SortOrder,
    ThroughputBucket,
)

_logger = get_logger("queuecockpit.persistence.sqlite")

_SORT_COLUMNS: dict[JobSortField, str] = {
    JobSortField.enqueue_time: "enqueue_ms",
    JobSortField.scheduled_at: "scheduled_ms",
    JobSortField.finish_time: "finish_ms",
    JobSortField.function: "function",
    JobSortField.status: "status",
    JobSortField.job_id: "job_id",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    function TEXT,
    status TEXT NOT NULL,
    queue_name TEXT,
    enqueue_ms INTEGER,
    scheduled_ms INTEGER,
    start_ms INTEGER,
    finish_ms INTEGER,
    success INTEGER,
    job_try INTEGER,
    payload_readable INTEGER NOT NULL DEFAULT 1,
    first_seen_ms INTEGER NOT NULL,
    last_seen_ms INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_function ON jobs(function);
CREATE INDEX IF NOT EXISTS idx_jobs_finish ON jobs(finish_ms);
CREATE INDEX IF NOT EXISTS idx_jobs_enqueue ON jobs(enqueue_ms);

CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    status TEXT NOT NULL,
    function TEXT,
    success INTEGER,
    finish_ms INTEGER,
    observed_ms INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_job ON job_events(job_id);
CREATE INDEX IF NOT EXISTS idx_events_finish ON job_events(finish_ms);
CREATE INDEX IF NOT EXISTS idx_events_status ON job_events(status);
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _dt_to_ms(value: datetime | None) -> int | None:
    if value is None:
        return None
    return int(value.timestamp() * 1000)


def _ms_to_dt(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC)


def _bool_to_int(value: bool | None) -> int | None:
    return None if value is None else int(value)


def _int_to_bool(value: Any) -> bool | None:
    return None if value is None else bool(value)


class SqliteHistoryStore:
    """A durable history store backed by a single SQLite database file."""

    def __init__(self, db_path: str | Path = "queuecockpit.sqlite") -> None:
        self._db_path = str(db_path)
        self._db: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    async def init(self) -> None:
        if self._db is not None:
            return
        if self._db_path not in {":memory:"} and "/" in self._db_path:
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self._db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA busy_timeout=5000")
        await self._db.executescript(_SCHEMA)
        await self._db.commit()
        _logger.info("history store ready", extra={"db_path": self._db_path})

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def _conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise HistoryStoreError("history store used before init()")
        return self._db

    async def record_snapshot(self, jobs: list[JobSummary]) -> int:
        db = self._conn
        now_ms = _now_ms()
        new_events = 0
        async with self._write_lock:
            for job in jobs:
                async with db.execute(
                    "SELECT status FROM jobs WHERE job_id = ?", (job.job_id,)
                ) as cur:
                    row = await cur.fetchone()
                previous_status = row["status"] if row else None

                await db.execute(
                    """
                    INSERT INTO jobs (
                        job_id, function, status, queue_name, enqueue_ms, scheduled_ms,
                        start_ms, finish_ms, success, job_try, payload_readable,
                        first_seen_ms, last_seen_ms
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(job_id) DO UPDATE SET
                        function = COALESCE(excluded.function, jobs.function),
                        status = excluded.status,
                        queue_name = COALESCE(excluded.queue_name, jobs.queue_name),
                        enqueue_ms = COALESCE(excluded.enqueue_ms, jobs.enqueue_ms),
                        scheduled_ms = COALESCE(excluded.scheduled_ms, jobs.scheduled_ms),
                        start_ms = COALESCE(excluded.start_ms, jobs.start_ms),
                        finish_ms = COALESCE(excluded.finish_ms, jobs.finish_ms),
                        success = COALESCE(excluded.success, jobs.success),
                        job_try = COALESCE(excluded.job_try, jobs.job_try),
                        payload_readable = excluded.payload_readable,
                        last_seen_ms = excluded.last_seen_ms
                    """,
                    (
                        job.job_id,
                        job.function,
                        job.status.value,
                        job.queue_name,
                        _dt_to_ms(job.enqueue_time),
                        _dt_to_ms(job.scheduled_at),
                        _dt_to_ms(job.start_time),
                        _dt_to_ms(job.finish_time),
                        _bool_to_int(job.success),
                        job.job_try,
                        int(job.payload_readable),
                        now_ms,
                        now_ms,
                    ),
                )

                if previous_status != job.status.value:
                    await db.execute(
                        """
                        INSERT INTO job_events
                            (job_id, status, function, success, finish_ms, observed_ms)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            job.job_id,
                            job.status.value,
                            job.function,
                            _bool_to_int(job.success),
                            _dt_to_ms(job.finish_time),
                            now_ms,
                        ),
                    )
                    new_events += 1
            await db.commit()
        return new_events

    async def get_history(self, query: JobQuery) -> PaginatedJobs:
        db = self._conn
        where: list[str] = []
        params: list[Any] = []
        if query.status is not None:
            where.append("status = ?")
            params.append(query.status.value)
        if query.function:
            where.append("function = ?")
            params.append(query.function)
        if query.search:
            where.append("(LOWER(job_id) LIKE ? OR LOWER(function) LIKE ?)")
            needle = f"%{query.search.lower()}%"
            params.extend([needle, needle])
        where_clause = f"WHERE {' AND '.join(where)}" if where else ""

        async with db.execute(f"SELECT COUNT(*) AS n FROM jobs {where_clause}", params) as cur:
            count_row = await cur.fetchone()
        total = int(count_row["n"]) if count_row else 0

        column = _SORT_COLUMNS[query.sort]
        direction = "DESC" if query.order is SortOrder.desc else "ASC"
        offset = (query.page - 1) * query.page_size
        async with db.execute(
            f"SELECT * FROM jobs {where_clause} "
            f"ORDER BY ({column} IS NULL), {column} {direction}, job_id ASC "
            f"LIMIT ? OFFSET ?",
            [*params, query.page_size, offset],
        ) as cur:
            rows = await cur.fetchall()

        items = [self._row_to_summary(row) for row in rows]
        return PaginatedJobs(items=items, total=total, page=query.page, page_size=query.page_size)

    async def get_job(self, job_id: str) -> JobSummary | None:
        db = self._conn
        async with db.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)) as cur:
            row = await cur.fetchone()
        return self._row_to_summary(row) if row else None

    async def get_job_history(self, job_id: str) -> list[JobEvent]:
        db = self._conn
        async with db.execute(
            "SELECT * FROM job_events WHERE job_id = ? ORDER BY observed_ms ASC, id ASC",
            (job_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            JobEvent(
                job_id=row["job_id"],
                status=JobStatus(row["status"]),
                function=row["function"],
                success=_int_to_bool(row["success"]),
                finish_time=_ms_to_dt(row["finish_ms"]),
                observed_at=_ms_to_dt(row["observed_ms"]),
            )
            for row in rows
        ]

    async def get_throughput(
        self,
        *,
        window: timedelta | None = None,
        buckets: int = 48,
    ) -> list[ThroughputBucket]:
        db = self._conn
        window = window or timedelta(hours=24)
        buckets = max(1, buckets)
        now = datetime.now(UTC)
        start = now - window
        start_ms = _dt_to_ms(start)
        bucket_seconds = window.total_seconds() / buckets
        out = [
            ThroughputBucket(
                start=start + timedelta(seconds=bucket_seconds * i),
                end=start + timedelta(seconds=bucket_seconds * (i + 1)),
            )
            for i in range(buckets)
        ]
        async with db.execute(
            "SELECT finish_ms, success FROM job_events "
            "WHERE status = ? AND finish_ms IS NOT NULL AND finish_ms >= ?",
            (JobStatus.complete.value, start_ms),
        ) as cur:
            rows = await cur.fetchall()
        for row in rows:
            finished = _ms_to_dt(row["finish_ms"])
            if finished is None or finished > now:
                continue
            offset = (finished - start).total_seconds()
            index = min(int(offset / bucket_seconds), buckets - 1)
            if _int_to_bool(row["success"]) is False:
                out[index].failed += 1
            else:
                out[index].completed += 1
        return out

    @staticmethod
    def _row_to_summary(row: aiosqlite.Row) -> JobSummary:
        return JobSummary(
            job_id=row["job_id"],
            status=JobStatus(row["status"]),
            function=row["function"],
            queue_name=row["queue_name"],
            job_try=row["job_try"],
            enqueue_time=_ms_to_dt(row["enqueue_ms"]),
            score=None,
            scheduled_at=_ms_to_dt(row["scheduled_ms"]),
            start_time=_ms_to_dt(row["start_ms"]),
            finish_time=_ms_to_dt(row["finish_ms"]),
            success=_int_to_bool(row["success"]),
            payload_readable=bool(row["payload_readable"]),
        )
