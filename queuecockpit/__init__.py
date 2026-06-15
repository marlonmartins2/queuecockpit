"""queuecockpit — a broker-agnostic observability dashboard for Python async task queues.

The public surface is intentionally tiny: import :func:`mount_cockpit` to attach the
dashboard to an existing FastAPI application, or :func:`create_app` to build a
standalone ASGI app. Both are wired lazily so that importing this package never
requires a Redis connection.
"""

from __future__ import annotations

from queuecockpit.api.app import create_app, mount_cockpit

__version__ = "0.1.0"

__all__ = ["__version__", "create_app", "mount_cockpit"]
