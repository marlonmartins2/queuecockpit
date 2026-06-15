"""Background poller that snapshots queue state into the history store.

It runs one cycle every ``interval`` seconds: pull a snapshot from the adapter and hand it
to the store (which dedupes). Each cycle gets a fresh correlation id, and any failure —
including a Redis outage — is logged and swallowed so the loop keeps running and the
dashboard stays up. This is what makes history outlive arq's ~1 day key expiry.
"""

from __future__ import annotations

import asyncio
import contextlib

from queuecockpit.core.adapter import QueueAdapter
from queuecockpit.core.logging import correlation_context, get_logger
from queuecockpit.persistence.store import HistoryStore

_logger = get_logger("queuecockpit.persistence.poller")


class SnapshotPoller:
    """Periodically records adapter snapshots into a :class:`HistoryStore`."""

    def __init__(
        self,
        adapter: QueueAdapter,
        store: HistoryStore,
        *,
        interval: float = 5.0,
    ) -> None:
        self._adapter = adapter
        self._store = store
        self._interval = max(0.1, interval)
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def run_once(self) -> int:
        """Run a single snapshot cycle. Never raises; returns the number of new events."""
        with correlation_context():
            try:
                jobs = await self._adapter.snapshot()
                recorded = await self._store.record_snapshot(jobs)
                _logger.info(
                    "snapshot recorded",
                    extra={"jobs": len(jobs), "new_events": recorded},
                )
                return recorded
            except Exception as error:  # the poller must survive any failure
                _logger.warning("snapshot cycle failed", extra={"error": str(error)})
                return 0

    def start(self) -> None:
        """Start the background loop (idempotent)."""
        if self.running:
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._loop(), name="queuecockpit-poller")
        _logger.info("poller started", extra={"interval": self._interval})

    async def stop(self) -> None:
        """Signal the loop to stop and wait for it to finish."""
        self._stop.set()
        if self._task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        _logger.info("poller stopped")

    async def _loop(self) -> None:
        while not self._stop.is_set():
            await self.run_once()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._interval)
            except TimeoutError:
                continue
