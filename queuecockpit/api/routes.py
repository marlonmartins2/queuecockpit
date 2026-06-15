"""JSON API routes, served under the cockpit's ``/api`` prefix.

Routes depend only on the :class:`~queuecockpit.core.adapter.QueueAdapter` and
:class:`~queuecockpit.persistence.store.HistoryStore` abstractions, resolved per-request
from the app's :class:`~queuecockpit.api.cockpit.Cockpit` (which starts lazily).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from starlette.requests import Request

from queuecockpit.api.cockpit import Cockpit
from queuecockpit.core.adapter import QueueAdapter
from queuecockpit.core.models import (
    HealthStatus,
    JobDetail,
    JobEvent,
    JobQuery,
    JobSortField,
    JobStatus,
    PaginatedJobs,
    QueueStats,
    SortOrder,
)
from queuecockpit.persistence.store import HistoryStore


async def get_cockpit(request: Request) -> Cockpit:
    cockpit: Cockpit = request.app.state.queuecockpit
    await cockpit.start()
    return cockpit


CockpitDep = Annotated[Cockpit, Depends(get_cockpit)]


async def get_adapter(cockpit: CockpitDep) -> QueueAdapter:
    return cockpit.adapter


AdapterDep = Annotated[QueueAdapter, Depends(get_adapter)]


def _require_store(cockpit: Cockpit) -> HistoryStore:
    if cockpit.store is None:
        raise HTTPException(status_code=404, detail="history is disabled")
    return cockpit.store


router = APIRouter()


@router.get("/health", response_model=HealthStatus, summary="Backend health")
async def health(response: Response, adapter: AdapterDep) -> HealthStatus:
    status = await adapter.health_check()
    response.status_code = 200 if status.ok else 503
    return status


@router.get("/jobs", response_model=PaginatedJobs, summary="List jobs")
async def list_jobs(
    cockpit: CockpitDep,
    status: Annotated[JobStatus | None, Query()] = None,
    function: Annotated[str | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    sort: Annotated[JobSortField, Query()] = JobSortField.enqueue_time,
    order: Annotated[SortOrder, Query()] = SortOrder.desc,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=1000)] = 25,
    source: Annotated[Literal["live", "history"], Query()] = "live",
) -> PaginatedJobs:
    query = JobQuery(
        status=status,
        function=function,
        search=search,
        sort=sort,
        order=order,
        page=page,
        page_size=page_size,
    )
    if source == "history":
        return await _require_store(cockpit).get_history(query)
    return await cockpit.adapter.list_jobs(query)


@router.get("/jobs/{job_id}", response_model=JobDetail, summary="Job detail")
async def get_job(job_id: str, cockpit: CockpitDep) -> JobDetail:
    detail = await cockpit.adapter.get_job(job_id)
    if detail is not None:
        return detail
    # Fall back to history for jobs whose arq keys have already expired.
    if cockpit.store is not None:
        summary = await cockpit.store.get_job(job_id)
        if summary is not None:
            return JobDetail(**summary.model_dump())
    raise HTTPException(status_code=404, detail=f"job {job_id!r} not found")


@router.get(
    "/jobs/{job_id}/history",
    response_model=list[JobEvent],
    summary="Job status history",
)
async def job_history(job_id: str, cockpit: CockpitDep) -> list[JobEvent]:
    return await _require_store(cockpit).get_job_history(job_id)


@router.post("/jobs/{job_id}/abort", summary="Abort a job")
async def abort_job(job_id: str, adapter: AdapterDep) -> dict[str, object]:
    aborted = await adapter.abort_job(job_id)
    return {"job_id": job_id, "aborted": aborted}


@router.post("/jobs/{job_id}/retry", summary="Re-enqueue a job")
async def retry_job(job_id: str, adapter: AdapterDep) -> dict[str, str]:
    new_job_id = await adapter.retry_job(job_id)
    return {"job_id": job_id, "new_job_id": new_job_id}


@router.get("/stats", response_model=QueueStats, summary="Queue statistics")
async def stats(
    cockpit: CockpitDep,
    window_hours: Annotated[float, Query(gt=0)] = 24.0,
    buckets: Annotated[int, Query(ge=1, le=500)] = 48,
) -> QueueStats:
    window = timedelta(hours=window_hours)
    result = await cockpit.adapter.get_stats(window=window, buckets=buckets)
    # Prefer history for the throughput timeline so it survives arq key expiry.
    if cockpit.store is not None:
        result.throughput = await cockpit.store.get_throughput(window=window, buckets=buckets)
    return result


@router.get("/history", response_model=PaginatedJobs, summary="Persisted job history")
async def history(
    cockpit: CockpitDep,
    status: Annotated[JobStatus | None, Query()] = None,
    function: Annotated[str | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    sort: Annotated[JobSortField, Query()] = JobSortField.finish_time,
    order: Annotated[SortOrder, Query()] = SortOrder.desc,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=1000)] = 25,
) -> PaginatedJobs:
    query = JobQuery(
        status=status,
        function=function,
        search=search,
        sort=sort,
        order=order,
        page=page,
        page_size=page_size,
    )
    return await _require_store(cockpit).get_history(query)
