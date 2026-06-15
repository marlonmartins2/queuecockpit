"""HTTP middleware: per-request correlation id."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from queuecockpit.core.logging import correlation_context

_HEADER = "x-request-id"


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Bind a correlation id for the request and echo it on the response.

    Reuses an inbound ``X-Request-ID`` header when present, otherwise generates one. The id
    is bound in a contextvar so every log line emitted while handling the request carries it.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(_HEADER)
        with correlation_context(incoming) as correlation_id:
            response = await call_next(request)
        response.headers[_HEADER] = correlation_id
        return response
