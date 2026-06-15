"""FastAPI layer: routers, exception handlers, static SPA serving and mount_cockpit()."""

from __future__ import annotations

from queuecockpit.api.app import create_app, mount_cockpit

__all__ = ["create_app", "mount_cockpit"]
