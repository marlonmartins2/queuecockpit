"""Typed exception hierarchy for queuecockpit.

The API layer maps these onto clean HTTP responses (see ``api/`` exception handlers).
Adapters raise the broker-facing ones; nothing else should leak ``redis`` or ``arq``
exceptions across the layer boundary.
"""

from __future__ import annotations


class QueueCockpitError(Exception):
    """Base class for every error raised by queuecockpit."""


class AdapterError(QueueCockpitError):
    """Base class for errors originating in a broker adapter."""


class AdapterConnectionError(AdapterError):
    """The broker backend (e.g. Redis) could not be reached.

    Raised after retries are exhausted. The dashboard surfaces this as an
    "unavailable" state rather than crashing.
    """


class PayloadDeserializationError(AdapterError):
    """A job payload (args/kwargs/result) could not be deserialized.

    This is handled internally to power graceful degradation: the offending job is
    still returned with its readable metadata and the payload marked ``unreadable``.
    It is *not* meant to propagate to the API as a failure.
    """

    def __init__(self, message: str, *, raw_preview: str | None = None) -> None:
        super().__init__(message)
        self.raw_preview = raw_preview


class JobNotFoundError(QueueCockpitError):
    """No job exists for the given id in the broker (and history, if consulted)."""

    def __init__(self, job_id: str) -> None:
        super().__init__(f"job {job_id!r} was not found")
        self.job_id = job_id


class JobActionError(QueueCockpitError):
    """Base class for failures while acting on a job (abort/retry)."""


class RetryNotPossibleError(JobActionError):
    """A job cannot be re-enqueued (e.g. its definition is unreadable)."""

    def __init__(self, job_id: str, reason: str) -> None:
        super().__init__(f"cannot retry job {job_id!r}: {reason}")
        self.job_id = job_id
        self.reason = reason


class AbortNotPossibleError(JobActionError):
    """A job cannot be aborted in its current state."""

    def __init__(self, job_id: str, reason: str) -> None:
        super().__init__(f"cannot abort job {job_id!r}: {reason}")
        self.job_id = job_id
        self.reason = reason


class HistoryStoreError(QueueCockpitError):
    """The history store could not complete an operation."""
