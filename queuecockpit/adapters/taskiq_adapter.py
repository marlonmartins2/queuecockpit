"""Planned TaskIQ adapter — the broker-agnostic extension point.

This is intentionally **not implemented** in v0.1. It exists to make the extension contract
concrete: a future ``TaskIQAdapter`` only needs to satisfy
:class:`~queuecockpit.core.adapter.QueueAdapter`, and nothing in the API or UI changes.

TODO(v0.2): implement against TaskIQ's result backend / broker:
  * ``health_check``  -> ping the configured result backend
  * ``list_jobs``     -> enumerate tasks from the broker/result backend
  * ``get_job``       -> read a single task's metadata + result
  * ``abort_job``     -> signal cancellation (TaskIQ ``AsyncBroker`` / labels)
  * ``retry_job``     -> re-kick the task with the same args/kwargs
  * ``get_stats`` / ``snapshot`` -> counts + throughput for the dashboard/poller

See ``adapters/arq_adapter.py`` for the reference implementation.
"""

from __future__ import annotations

from typing import Any, NoReturn


class TaskIQAdapter:
    """Stub placeholder for a future TaskIQ implementation of ``QueueAdapter``."""

    name = "taskiq"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        _not_implemented()


def _not_implemented() -> NoReturn:
    raise NotImplementedError(
        "The TaskIQ adapter is not implemented yet. queuecockpit v0.1 targets arq; "
        "TaskIQ is planned for a future release. See adapters/taskiq_adapter.py."
    )
