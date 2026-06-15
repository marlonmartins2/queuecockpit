"""Structured (JSON) logging with a request/task correlation id.

A correlation id is carried in a :class:`contextvars.ContextVar` so it survives across
``await`` boundaries and background tasks. The API middleware sets it per request; the
poller sets a fresh one per cycle. The :class:`JsonFormatter` injects it into every log
line, alongside any ``extra=`` fields passed to the logger.
"""

from __future__ import annotations

import contextvars
import datetime as dt
import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

_correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "queuecockpit_correlation_id", default=None
)

# Attributes already present on a stdlib LogRecord; everything else is treated as an
# ``extra`` field and merged into the JSON payload.
_RESERVED_LOG_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
    }
)


def get_correlation_id() -> str | None:
    """Return the correlation id bound to the current context, if any."""
    return _correlation_id.get()


def set_correlation_id(value: str | None) -> contextvars.Token[str | None]:
    """Bind ``value`` as the current correlation id and return the reset token."""
    return _correlation_id.set(value)


def new_correlation_id() -> str:
    """Generate, bind and return a fresh correlation id."""
    cid = uuid.uuid4().hex
    _correlation_id.set(cid)
    return cid


@contextmanager
def correlation_context(value: str | None = None) -> Iterator[str]:
    """Bind a correlation id for the duration of the ``with`` block.

    Generates one when ``value`` is omitted. The previous value is restored on exit.
    """
    cid = value or uuid.uuid4().hex
    token = _correlation_id.set(cid)
    try:
        yield cid
    finally:
        _correlation_id.reset(token)


class JsonFormatter(logging.Formatter):
    """Render log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": dt.datetime.fromtimestamp(record.created, tz=dt.UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        cid = get_correlation_id()
        if cid is not None:
            payload["correlation_id"] = cid

        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack_info"] = self.formatStack(record.stack_info)

        return json.dumps(payload, default=str)


def configure_logging(level: int | str = "INFO", *, json_logs: bool = True) -> None:
    """Install a single root handler. Safe to call more than once."""
    handler = logging.StreamHandler()
    if json_logs:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-8s %(name)s :: %(message)s")
        )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)


def get_logger(name: str) -> logging.Logger:
    """Return a logger namespaced under the package."""
    return logging.getLogger(name)
