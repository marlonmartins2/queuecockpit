"""Tests for the core Pydantic models."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from queuecockpit.core.models import (
    JobDetail,
    JobQuery,
    JobStatus,
    JobSummary,
    PaginatedJobs,
    Payload,
    QueueStats,
    StatusCounts,
    ThroughputBucket,
)


def test_job_status_values_match_arq() -> None:
    assert {s.value for s in JobStatus} == {
        "deferred",
        "queued",
        "in_progress",
        "complete",
        "not_found",
    }


def test_payload_readable_and_unreadable_helpers() -> None:
    readable = Payload.of({"a": 1})
    assert readable.readable is True
    assert readable.value == {"a": 1}
    assert readable.reason is None

    bad = Payload.unreadable("pickle: no module named 'app'", raw_preview="80049512...")
    assert bad.readable is False
    assert bad.value is None
    assert "pickle" in (bad.reason or "")
    assert bad.raw_preview == "80049512..."


def test_status_counts_total_is_computed() -> None:
    counts = StatusCounts(deferred=1, queued=2, in_progress=3, complete=4)
    assert counts.total == 10
    assert counts.model_dump()["total"] == 10


def test_paginated_jobs_pages_is_computed() -> None:
    page = PaginatedJobs(items=[], total=0, page=1, page_size=25)
    assert page.pages == 0

    page = PaginatedJobs(items=[], total=51, page=1, page_size=25)
    assert page.pages == 3


def test_job_detail_round_trips_through_json() -> None:
    detail = JobDetail(
        job_id="abc",
        status=JobStatus.complete,
        function="send_email",
        enqueue_time=datetime(2026, 1, 1, tzinfo=UTC),
        success=True,
        arguments=Payload.of({"args": [1, 2], "kwargs": {"to": "a@b.c"}}),
        result=Payload.of("ok"),
        execution_ms=12.5,
    )
    restored = JobDetail.model_validate_json(detail.model_dump_json())
    assert restored == detail
    assert restored.status is JobStatus.complete
    assert restored.arguments is not None
    assert restored.arguments.value == {"args": [1, 2], "kwargs": {"to": "a@b.c"}}


def test_job_detail_is_a_job_summary() -> None:
    detail = JobDetail(job_id="x", status=JobStatus.queued)
    assert isinstance(detail, JobSummary)
    assert detail.payload_readable is True


@pytest.mark.parametrize("bad", [{"page": 0}, {"page_size": 0}, {"page_size": 5000}])
def test_job_query_validation(bad: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        JobQuery(**bad)


def test_job_query_defaults() -> None:
    query = JobQuery()
    assert query.page == 1
    assert query.page_size == 25
    assert query.order.value == "desc"
    assert query.sort.value == "enqueue_time"


def test_queue_stats_serialization() -> None:
    now = datetime(2026, 6, 1, tzinfo=UTC)
    stats = QueueStats(
        counts=StatusCounts(queued=2),
        throughput=[ThroughputBucket(start=now, end=now, completed=1, failed=0)],
        generated_at=now,
    )
    dumped = stats.model_dump()
    assert dumped["counts"]["queued"] == 2
    assert dumped["counts"]["total"] == 2
    assert len(dumped["throughput"]) == 1
