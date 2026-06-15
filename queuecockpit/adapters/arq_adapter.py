"""Arq implementation of the :class:`~queuecockpit.core.adapter.QueueAdapter` protocol.

Design notes
------------
* **Parsing is delegated to arq.** We only read Redis directly to *enumerate* jobs (scan the
  queue sorted-set and the key prefixes). Every payload is decoded with arq's own
  ``deserialize_job`` / ``deserialize_result`` so we stay correct across arq versions and
  honour a custom serializer.
* **Graceful degradation.** A job whose definition or result cannot be deserialized is never
  dropped: we surface its readable metadata (status, scheduled time, attempts) and mark the
  payload ``unreadable``. ``JobDef`` and ``JobResult`` live in separate keys, so we try both
  and merge — one being unreadable does not hide the other.
* **Non-blocking abort.** ``arq.jobs.Job.abort`` waits for the worker to publish a result,
  which would block a dashboard request. We instead register the abort by adding the id to
  the ``arq:abort`` sorted set (exactly what arq does internally), and return immediately.
* **Resilience.** Read paths retry with exponential backoff and surface
  :class:`AdapterConnectionError` once exhausted, so a flaky Redis never crashes the dashboard.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from arq.connections import ArqRedis, RedisSettings, create_pool
from arq.constants import (
    abort_jobs_ss,
    default_queue_name,
    in_progress_key_prefix,
    job_key_prefix,
    result_key_prefix,
    retry_key_prefix,
)
from arq.jobs import deserialize_job, deserialize_result
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError
from redis.exceptions import TimeoutError as RedisTimeoutError

from queuecockpit.core.errors import (
    AdapterConnectionError,
    JobNotFoundError,
    RetryNotPossibleError,
)
from queuecockpit.core.logging import get_logger
from queuecockpit.core.models import (
    HealthStatus,
    JobDetail,
    JobQuery,
    JobSortField,
    JobStatus,
    JobSummary,
    PaginatedJobs,
    Payload,
    QueueStats,
    SortOrder,
    StatusCounts,
    ThroughputBucket,
)

_logger = get_logger("queuecockpit.adapters.arq")

# Bytes-to-dict deserializer matching arq's ``job_deserializer`` hook.
Deserializer = Callable[[bytes], dict[str, Any]]

_CONNECTION_ERRORS = (RedisConnectionError, RedisTimeoutError, OSError)

_MAX_JSON_DEPTH = 6
_MAX_JSON_ITEMS = 200
_MAX_STR_LEN = 10_000
_RAW_PREVIEW_BYTES = 64

# A job whose queue score is only marginally ahead of "now" was effectively enqueued for
# immediate execution; only jobs scheduled meaningfully into the future are "deferred".
# This grace absorbs wall-clock jitter between enqueue and read (which would otherwise
# misclassify a just-enqueued job as deferred).
_DEFERRED_GRACE_MS = 1_000


def _now_ms() -> int:
    return int(time.time() * 1000)


def _status_from_score(score: int, now: int) -> JobStatus:
    return JobStatus.deferred if score > now + _DEFERRED_GRACE_MS else JobStatus.queued


def _ms_to_datetime(ms: int | float | None) -> datetime | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def _aware(value: datetime | None) -> datetime | None:
    """Normalise an arq datetime to timezone-aware UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _decode(value: Any) -> str:
    return value.decode() if isinstance(value, (bytes, bytearray)) else str(value)


def to_jsonable(value: Any, *, _depth: int = 0) -> Any:
    """Convert an arbitrary (already-deserialized) value into a JSON-safe form.

    Unknown objects fall back to ``repr`` so even exotic-but-picklable payloads render,
    and the structure is bounded in depth/size to keep responses sane.
    """
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= _MAX_STR_LEN else value[:_MAX_STR_LEN] + "…(truncated)"
    if _depth >= _MAX_JSON_DEPTH:
        return _safe_repr(value)
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item, _depth=_depth + 1) for item in list(value)[:_MAX_JSON_ITEMS]]
    if isinstance(value, dict):
        return {
            str(key): to_jsonable(val, _depth=_depth + 1)
            for key, val in list(value.items())[:_MAX_JSON_ITEMS]
        }
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value[:_RAW_PREVIEW_BYTES].hex()
    return _safe_repr(value)


def _safe_repr(value: Any) -> str:
    try:
        text = repr(value)
    except Exception:
        return f"<unrepresentable {type(value).__name__}>"
    return text if len(text) <= _MAX_STR_LEN else text[:_MAX_STR_LEN] + "…(truncated)"


def _raw_preview(blob: bytes | None) -> str | None:
    if not blob:
        return None
    return blob[:_RAW_PREVIEW_BYTES].hex()


def _render_error(result: Any) -> str:
    if isinstance(result, BaseException):
        return f"{type(result).__name__}: {result}"
    return _safe_repr(result)


def _parse_int(blob: bytes | None) -> int | None:
    if not blob:
        return None
    try:
        return int(blob)
    except (ValueError, TypeError):
        return None


@dataclass(slots=True)
class _Entry:
    """A discovered job id with its derived status and (optional) queue score."""

    status: JobStatus
    score: int | None = None


@dataclass(slots=True)
class _Decoded:
    """Outcome of attempting to deserialize a job blob."""

    obj: Any | None
    error: str | None


class ArqAdapter:
    """Read/act over an arq queue stored in Redis."""

    def __init__(
        self,
        redis: ArqRedis,
        *,
        queue_name: str | None = None,
        deserializer: Deserializer | None = None,
        job_key_prefix: str = job_key_prefix,
        in_progress_key_prefix: str = in_progress_key_prefix,
        result_key_prefix: str = result_key_prefix,
        retry_key_prefix: str = retry_key_prefix,
        abort_jobs_key: str = abort_jobs_ss,
        retry_attempts: int = 3,
        retry_base_delay: float = 0.1,
    ) -> None:
        self._redis = redis
        self._queue_name = queue_name or default_queue_name
        self._deserializer = deserializer
        self._job_prefix = job_key_prefix
        self._in_progress_prefix = in_progress_key_prefix
        self._result_prefix = result_key_prefix
        self._retry_prefix = retry_key_prefix
        self._abort_key = abort_jobs_key
        self._retry_attempts = max(1, retry_attempts)
        self._retry_base_delay = retry_base_delay

    @classmethod
    async def from_url(
        cls,
        redis_url: str,
        *,
        queue_name: str | None = None,
        deserializer: Deserializer | None = None,
        **kwargs: Any,
    ) -> ArqAdapter:
        """Build an adapter backed by a fresh connection pool for ``redis_url``."""
        settings = RedisSettings.from_dsn(redis_url)
        redis = await create_pool(
            settings,
            job_deserializer=deserializer,
            default_queue_name=queue_name or default_queue_name,
        )
        return cls(redis, queue_name=queue_name, deserializer=deserializer, **kwargs)

    @property
    def name(self) -> str:
        return "arq"

    # -- resilience ---------------------------------------------------------------

    async def _read(self, factory: Callable[[], Awaitable[Any]]) -> Any:
        """Run a read operation, retrying transient connection failures."""
        delay = self._retry_base_delay
        last_error: Exception | None = None
        for attempt in range(self._retry_attempts):
            try:
                return await factory()
            except _CONNECTION_ERRORS as error:
                last_error = error
                _logger.warning(
                    "redis operation failed",
                    extra={
                        "attempt": attempt + 1,
                        "max": self._retry_attempts,
                        "error": str(error),
                    },
                )
                if attempt + 1 < self._retry_attempts:
                    await asyncio.sleep(delay)
                    delay *= 2
        raise AdapterConnectionError(
            f"Redis unavailable after {self._retry_attempts} attempts: {last_error}"
        ) from last_error

    # -- enumeration --------------------------------------------------------------

    async def _scan_ids(self, prefix: str) -> list[str]:
        ids: list[str] = []
        async for key in self._redis.scan_iter(match=f"{prefix}*", count=500):
            ids.append(_decode(key).removeprefix(prefix))
        return ids

    async def _enumerate(self) -> dict[str, _Entry]:
        """Discover every known job id and derive its status.

        Priority follows arq's own derivation: complete > in_progress > queued/deferred.
        """
        entries: dict[str, _Entry] = {}
        now = _now_ms()

        queued = await self._redis.zrange(self._queue_name, 0, -1, withscores=True)
        for member, score in queued:
            job_id = _decode(member)
            score_int = int(score)
            entries[job_id] = _Entry(status=_status_from_score(score_int, now), score=score_int)

        for job_id in await self._scan_ids(self._in_progress_prefix):
            previous = entries.get(job_id)
            entries[job_id] = _Entry(
                status=JobStatus.in_progress,
                score=previous.score if previous else None,
            )

        for job_id in await self._scan_ids(self._result_prefix):
            previous = entries.get(job_id)
            entries[job_id] = _Entry(
                status=JobStatus.complete,
                score=previous.score if previous else None,
            )

        return entries

    # -- deserialization helpers --------------------------------------------------

    def _decode_job(self, blob: bytes | None) -> _Decoded:
        if not blob:
            return _Decoded(obj=None, error="payload missing or expired")
        try:
            return _Decoded(obj=deserialize_job(blob, deserializer=self._deserializer), error=None)
        except Exception as error:
            return _Decoded(obj=None, error=f"{type(error).__name__}: {error}")

    def _decode_result(self, blob: bytes | None) -> _Decoded:
        if not blob:
            return _Decoded(obj=None, error="payload missing or expired")
        try:
            return _Decoded(
                obj=deserialize_result(blob, deserializer=self._deserializer), error=None
            )
        except Exception as error:
            return _Decoded(obj=None, error=f"{type(error).__name__}: {error}")

    # -- summaries ----------------------------------------------------------------

    async def _build_summaries(self, entries: dict[str, _Entry]) -> list[JobSummary]:
        if not entries:
            return []
        ordered = list(entries.items())
        async with self._redis.pipeline(transaction=False) as pipe:
            for job_id, entry in ordered:
                primary = (
                    self._result_prefix if entry.status is JobStatus.complete else self._job_prefix
                )
                pipe.get(f"{primary}{job_id}")
                pipe.get(f"{self._retry_prefix}{job_id}")
            blobs: list[Any] = await pipe.execute()

        summaries: list[JobSummary] = []
        for index, (job_id, entry) in enumerate(ordered):
            primary_blob = blobs[index * 2]
            retry_blob = blobs[index * 2 + 1]
            summaries.append(self._summary_from(job_id, entry, primary_blob, retry_blob))
        return summaries

    def _summary_from(
        self,
        job_id: str,
        entry: _Entry,
        blob: bytes | None,
        retry_blob: bytes | None,
    ) -> JobSummary:
        scheduled_at = _ms_to_datetime(entry.score)
        if entry.status is JobStatus.complete:
            decoded = self._decode_result(blob)
            result = decoded.obj
            if result is not None:
                return JobSummary(
                    job_id=job_id,
                    status=entry.status,
                    function=result.function,
                    queue_name=result.queue_name,
                    job_try=result.job_try,
                    enqueue_time=_aware(result.enqueue_time),
                    score=entry.score,
                    scheduled_at=scheduled_at,
                    start_time=_aware(result.start_time),
                    finish_time=_aware(result.finish_time),
                    success=result.success,
                    payload_readable=True,
                )
        else:
            decoded = self._decode_job(blob)
            job = decoded.obj
            if job is not None:
                return JobSummary(
                    job_id=job_id,
                    status=entry.status,
                    function=job.function,
                    job_try=job.job_try,
                    enqueue_time=_aware(job.enqueue_time),
                    score=entry.score,
                    scheduled_at=scheduled_at,
                    payload_readable=True,
                )

        # Unreadable: keep everything we can still read.
        return JobSummary(
            job_id=job_id,
            status=entry.status,
            function=None,
            job_try=_parse_int(retry_blob),
            score=entry.score,
            scheduled_at=scheduled_at,
            payload_readable=False,
        )

    # -- filtering / sorting / pagination ----------------------------------------

    @staticmethod
    def _sort_value(summary: JobSummary, field: JobSortField) -> Any:
        return {
            JobSortField.enqueue_time: summary.enqueue_time,
            JobSortField.scheduled_at: summary.scheduled_at,
            JobSortField.finish_time: summary.finish_time,
            JobSortField.function: summary.function,
            JobSortField.status: summary.status,
            JobSortField.job_id: summary.job_id,
        }[field]

    def _filter_sort_paginate(self, summaries: list[JobSummary], query: JobQuery) -> PaginatedJobs:
        items = summaries
        if query.status is not None:
            items = [s for s in items if s.status is query.status]
        if query.function:
            items = [s for s in items if s.function == query.function]
        if query.search:
            needle = query.search.lower()
            items = [
                s
                for s in items
                if needle in s.job_id.lower() or (s.function and needle in s.function.lower())
            ]

        present = [s for s in items if self._sort_value(s, query.sort) is not None]
        missing = [s for s in items if self._sort_value(s, query.sort) is None]
        present.sort(
            key=lambda s: self._sort_value(s, query.sort),
            reverse=query.order is SortOrder.desc,
        )
        ordered = present + missing  # undefined sort keys always sort last

        total = len(ordered)
        start = (query.page - 1) * query.page_size
        page_items = ordered[start : start + query.page_size]
        return PaginatedJobs(
            items=page_items, total=total, page=query.page, page_size=query.page_size
        )

    # -- public API ---------------------------------------------------------------

    async def health_check(self) -> HealthStatus:
        async def _op() -> HealthStatus:
            start = time.perf_counter()
            await self._redis.ping()
            latency_ms = (time.perf_counter() - start) * 1000
            return HealthStatus(
                ok=True,
                adapter=self.name,
                backend="redis",
                queue_name=self._queue_name,
                latency_ms=round(latency_ms, 3),
            )

        try:
            health: HealthStatus = await self._read(_op)
            return health
        except AdapterConnectionError as error:
            return HealthStatus(
                ok=False,
                adapter=self.name,
                backend="redis",
                queue_name=self._queue_name,
                detail=str(error),
            )

    async def list_jobs(self, query: JobQuery) -> PaginatedJobs:
        async def _op() -> PaginatedJobs:
            entries = await self._enumerate()
            summaries = await self._build_summaries(entries)
            return self._filter_sort_paginate(summaries, query)

        result: PaginatedJobs = await self._read(_op)
        return result

    async def snapshot(self) -> list[JobSummary]:
        async def _op() -> list[JobSummary]:
            entries = await self._enumerate()
            return await self._build_summaries(entries)

        result: list[JobSummary] = await self._read(_op)
        return result

    async def get_job(self, job_id: str) -> JobDetail | None:
        async def _op() -> JobDetail | None:
            async with self._redis.pipeline(transaction=False) as pipe:
                pipe.exists(f"{self._result_prefix}{job_id}")
                pipe.exists(f"{self._in_progress_prefix}{job_id}")
                pipe.zscore(self._queue_name, job_id)
                pipe.get(f"{self._result_prefix}{job_id}")
                pipe.get(f"{self._job_prefix}{job_id}")
                pipe.get(f"{self._retry_prefix}{job_id}")
                (
                    has_result,
                    has_in_progress,
                    score,
                    result_blob,
                    job_blob,
                    retry_blob,
                ) = await pipe.execute()

            status = self._derive_status(bool(has_result), bool(has_in_progress), score)
            if status is JobStatus.not_found:
                return None
            return self._detail_from(job_id, status, score, result_blob, job_blob, retry_blob)

        result: JobDetail | None = await self._read(_op)
        return result

    @staticmethod
    def _derive_status(has_result: bool, has_in_progress: bool, score: Any) -> JobStatus:
        if has_result:
            return JobStatus.complete
        if has_in_progress:
            return JobStatus.in_progress
        if score is None:
            return JobStatus.not_found
        return _status_from_score(int(score), _now_ms())

    def _detail_from(
        self,
        job_id: str,
        status: JobStatus,
        score: Any,
        result_blob: bytes | None,
        job_blob: bytes | None,
        retry_blob: bytes | None,
    ) -> JobDetail:
        decoded_result = self._decode_result(result_blob) if result_blob else _Decoded(None, None)
        decoded_job = self._decode_job(job_blob) if job_blob else _Decoded(None, None)
        job = decoded_job.obj
        result = decoded_result.obj

        function = (job.function if job else None) or (result.function if result else None)
        enqueue_time = _aware(job.enqueue_time if job else None) or _aware(
            result.enqueue_time if result else None
        )
        job_try = (
            (result.job_try if result else None)
            or (job.job_try if job else None)
            or _parse_int(retry_blob)
        )
        score_int = int(score) if score is not None else None
        scheduled_at = _ms_to_datetime(score_int)

        arguments = self._build_arguments(
            job, result, decoded_job, decoded_result, job_blob, result_blob
        )
        result_payload, error = self._build_result(status, result, decoded_result, result_blob)

        start_time = _aware(result.start_time if result else None)
        finish_time = _aware(result.finish_time if result else None)
        execution_ms = _duration_ms(start_time, finish_time)
        enqueue_to_start_ms = _duration_ms(enqueue_time, start_time)

        payload_readable = arguments.readable and (
            result_payload is None or result_payload.readable
        )

        return JobDetail(
            job_id=job_id,
            status=status,
            function=function,
            queue_name=result.queue_name if result else None,
            job_try=job_try,
            enqueue_time=enqueue_time,
            score=score_int,
            scheduled_at=scheduled_at,
            start_time=start_time,
            finish_time=finish_time,
            success=result.success if result else None,
            payload_readable=payload_readable,
            arguments=arguments,
            result=result_payload,
            error=error,
            execution_ms=execution_ms,
            enqueue_to_start_ms=enqueue_to_start_ms,
        )

    @staticmethod
    def _build_arguments(
        job: Any,
        result: Any,
        decoded_job: _Decoded,
        decoded_result: _Decoded,
        job_blob: bytes | None,
        result_blob: bytes | None,
    ) -> Payload:
        source = job if job is not None else result
        if source is not None:
            return Payload.of(
                {"args": to_jsonable(list(source.args)), "kwargs": to_jsonable(dict(source.kwargs))}
            )
        reason = decoded_job.error or decoded_result.error or "payload missing or expired"
        return Payload.unreadable(reason, raw_preview=_raw_preview(job_blob or result_blob))

    @staticmethod
    def _build_result(
        status: JobStatus,
        result: Any,
        decoded_result: _Decoded,
        result_blob: bytes | None,
    ) -> tuple[Payload | None, str | None]:
        if status is not JobStatus.complete:
            return None, None
        if result is None:
            reason = decoded_result.error or "payload missing or expired"
            return Payload.unreadable(reason, raw_preview=_raw_preview(result_blob)), None
        if result.success:
            return Payload.of(to_jsonable(result.result)), None
        return None, _render_error(result.result)

    async def abort_job(self, job_id: str) -> bool:
        async def _op() -> bool:
            entries = await self._enumerate()
            # also consider a complete/in-progress job that vanished from the queue
            known = job_id in entries
            if not known:
                exists = await self._redis.exists(
                    f"{self._job_prefix}{job_id}", f"{self._result_prefix}{job_id}"
                )
                known = bool(exists)
            if not known:
                raise JobNotFoundError(job_id)
            await self._redis.zadd(self._abort_key, {job_id: _now_ms()})
            _logger.info("abort requested", extra={"job_id": job_id})
            return True

        result: bool = await self._read(_op)
        return result

    async def retry_job(self, job_id: str) -> str:
        # Resolve the definition first (a read we can safely retry)...
        async def _load() -> tuple[str, list[Any], dict[str, Any]]:
            async with self._redis.pipeline(transaction=False) as pipe:
                pipe.get(f"{self._job_prefix}{job_id}")
                pipe.get(f"{self._result_prefix}{job_id}")
                job_blob, result_blob = await pipe.execute()
            source = self._decode_job(job_blob).obj or self._decode_result(result_blob).obj
            if source is None:
                if job_blob is None and result_blob is None:
                    raise JobNotFoundError(job_id)
                raise RetryNotPossibleError(job_id, "job definition could not be deserialized")
            return source.function, list(source.args), dict(source.kwargs)

        function, args, kwargs = await self._read(_load)

        # ...then enqueue exactly once (not inside the retry loop, to avoid duplicates).
        try:
            new_job = await self._redis.enqueue_job(function, *args, **kwargs)
        except _CONNECTION_ERRORS as error:
            raise AdapterConnectionError(
                f"Redis unavailable while re-enqueuing: {error}"
            ) from error
        except RedisError as error:
            raise RetryNotPossibleError(job_id, str(error)) from error
        if new_job is None:
            raise RetryNotPossibleError(job_id, "the queue refused to accept the re-enqueued job")
        _logger.info("job re-enqueued", extra={"job_id": job_id, "new_job_id": str(new_job.job_id)})
        return str(new_job.job_id)

    async def get_stats(
        self,
        *,
        window: timedelta | None = None,
        buckets: int = 48,
    ) -> QueueStats:
        async def _op() -> QueueStats:
            entries = await self._enumerate()
            summaries = await self._build_summaries(entries)
            counts = StatusCounts(
                deferred=sum(1 for s in summaries if s.status is JobStatus.deferred),
                queued=sum(1 for s in summaries if s.status is JobStatus.queued),
                in_progress=sum(1 for s in summaries if s.status is JobStatus.in_progress),
                complete=sum(1 for s in summaries if s.status is JobStatus.complete),
            )
            now = datetime.now(UTC)
            throughput = _build_throughput(summaries, window or timedelta(hours=24), buckets, now)
            return QueueStats(counts=counts, throughput=throughput, generated_at=now)

        result: QueueStats = await self._read(_op)
        return result

    async def close(self) -> None:
        try:
            await self._redis.aclose()
        except Exception as error:
            _logger.warning("error closing redis connection", extra={"error": str(error)})


def _duration_ms(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return (end - start).total_seconds() * 1000


def _build_throughput(
    summaries: list[JobSummary],
    window: timedelta,
    buckets: int,
    now: datetime,
) -> list[ThroughputBucket]:
    buckets = max(1, buckets)
    start = now - window
    span_seconds = window.total_seconds()
    bucket_seconds = span_seconds / buckets
    out: list[ThroughputBucket] = [
        ThroughputBucket(
            start=start + timedelta(seconds=bucket_seconds * i),
            end=start + timedelta(seconds=bucket_seconds * (i + 1)),
        )
        for i in range(buckets)
    ]
    for summary in summaries:
        if summary.status is not JobStatus.complete or summary.finish_time is None:
            continue
        finished = summary.finish_time
        if finished < start or finished > now:
            continue
        offset = (finished - start).total_seconds()
        index = min(int(offset / bucket_seconds), buckets - 1)
        if summary.success is False:
            out[index].failed += 1
        else:
            out[index].completed += 1
    return out
