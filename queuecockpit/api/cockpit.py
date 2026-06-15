"""Runtime wiring of adapter + history store + poller, with lazy startup.

Startup is lazy and idempotent so the same object works whether it is driven by an ASGI
lifespan (standalone server) or by the first request (when mounted into an app whose
lifespan we do not control). Components the caller injects are not closed by us; ones we
create, we own and clean up.
"""

from __future__ import annotations

import asyncio

from queuecockpit.adapters.arq_adapter import ArqAdapter
from queuecockpit.core.adapter import QueueAdapter
from queuecockpit.core.config import CockpitSettings
from queuecockpit.core.logging import get_logger
from queuecockpit.persistence.poller import SnapshotPoller
from queuecockpit.persistence.sqlite_store import SqliteHistoryStore
from queuecockpit.persistence.store import HistoryStore

_logger = get_logger("queuecockpit.api.cockpit")


class Cockpit:
    """Owns the adapter, history store and poller for one dashboard instance."""

    def __init__(
        self,
        *,
        settings: CockpitSettings,
        adapter: QueueAdapter | None = None,
        store: HistoryStore | None = None,
    ) -> None:
        self._settings = settings
        self._adapter = adapter
        self._store = store
        self._poller: SnapshotPoller | None = None
        self._owns_adapter = adapter is None
        self._owns_store = store is None
        self._started = False
        self._lock = asyncio.Lock()

    @property
    def settings(self) -> CockpitSettings:
        return self._settings

    @property
    def adapter(self) -> QueueAdapter:
        if self._adapter is None:
            raise RuntimeError("cockpit accessed before start()")
        return self._adapter

    @property
    def store(self) -> HistoryStore | None:
        return self._store

    @property
    def poller(self) -> SnapshotPoller | None:
        return self._poller

    @property
    def started(self) -> bool:
        return self._started

    async def start(self) -> None:
        """Create/initialise components and start the poller. Idempotent."""
        if self._started:
            return
        async with self._lock:
            if self._started:
                return
            if self._adapter is None:
                self._adapter = await ArqAdapter.from_url(
                    self._settings.redis_url, queue_name=self._settings.queue_name
                )
            if self._store is None and self._settings.history_enabled:
                self._store = SqliteHistoryStore(self._settings.history_db_path)
                self._owns_store = True
            if self._store is not None:
                await self._store.init()
                self._poller = SnapshotPoller(
                    self._adapter,
                    self._store,
                    interval=self._settings.poll_interval_seconds,
                )
                self._poller.start()
            self._started = True
            _logger.info(
                "cockpit started",
                extra={"history": self._store is not None, "adapter": self._adapter.name},
            )

    async def shutdown(self) -> None:
        """Stop the poller and close any components we created."""
        async with self._lock:
            if self._poller is not None:
                await self._poller.stop()
                self._poller = None
            if self._owns_store and self._store is not None:
                await self._store.close()
            if self._owns_adapter and self._adapter is not None:
                await self._adapter.close()
            self._started = False
            _logger.info("cockpit stopped")
