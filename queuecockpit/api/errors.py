"""Map typed domain errors onto clean JSON HTTP responses."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.requests import Request

from queuecockpit.core.errors import (
    AbortNotPossibleError,
    AdapterConnectionError,
    HistoryStoreError,
    JobNotFoundError,
    QueueCockpitError,
    RetryNotPossibleError,
)
from queuecockpit.core.logging import get_correlation_id, get_logger

_logger = get_logger("queuecockpit.api")


class ErrorResponse(BaseModel):
    """Uniform error envelope returned for every handled exception."""

    error: str
    detail: str
    correlation_id: str | None = None


def _response(status_code: int, exc: Exception) -> JSONResponse:
    body = ErrorResponse(
        error=type(exc).__name__,
        detail=str(exc),
        correlation_id=get_correlation_id(),
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    """Install handlers that translate the typed error hierarchy into HTTP responses."""

    async def not_found(request: Request, exc: Exception) -> JSONResponse:
        return _response(404, exc)

    async def conflict(request: Request, exc: Exception) -> JSONResponse:
        return _response(409, exc)

    async def unavailable(request: Request, exc: Exception) -> JSONResponse:
        _logger.warning("backend unavailable", extra={"error": str(exc)})
        return _response(503, exc)

    async def internal(request: Request, exc: Exception) -> JSONResponse:
        _logger.error("unhandled queuecockpit error", extra={"error": str(exc)})
        return _response(500, exc)

    app.add_exception_handler(JobNotFoundError, not_found)
    app.add_exception_handler(RetryNotPossibleError, conflict)
    app.add_exception_handler(AbortNotPossibleError, conflict)
    app.add_exception_handler(AdapterConnectionError, unavailable)
    app.add_exception_handler(HistoryStoreError, unavailable)
    # Base class last: a catch-all for any other queuecockpit error.
    app.add_exception_handler(QueueCockpitError, internal)
