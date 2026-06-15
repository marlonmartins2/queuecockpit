"""Application assembly: ``create_app`` (standalone) and ``mount_cockpit`` (embed)."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from queuecockpit.api.cockpit import Cockpit
from queuecockpit.api.errors import register_exception_handlers
from queuecockpit.api.middleware import CorrelationIdMiddleware
from queuecockpit.api.routes import router as api_router
from queuecockpit.core.config import CockpitSettings
from queuecockpit.core.logging import configure_logging
from queuecockpit.web import STATIC_DIR

_PLACEHOLDER_HTML = """\
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>queuecockpit</title>
<style>
  body { font-family: ui-sans-serif, system-ui, sans-serif; margin: 4rem auto; max-width: 40rem;
         color: #0f172a; line-height: 1.6; padding: 0 1rem; }
  code { background: #f1f5f9; padding: .1rem .35rem; border-radius: .25rem; }
  a { color: #2563eb; }
</style></head>
<body>
  <h1>queuecockpit</h1>
  <p>The API is running, but the dashboard UI has not been built into this install.</p>
  <p>Build it with <code>make web</code>, or explore the API at
     <a href="api/health">api/health</a> and <a href="docs">docs</a>.</p>
</body>
</html>
"""


def _settings_from(
    settings: CockpitSettings | None,
    redis_url: str | None,
    overrides: dict[str, Any],
) -> CockpitSettings:
    base = settings or CockpitSettings()
    update: dict[str, Any] = {k: v for k, v in overrides.items() if v is not None}
    if redis_url is not None:
        update["redis_url"] = redis_url
    return base.model_copy(update=update) if update else base


def _install_spa(app: FastAPI) -> None:
    """Serve the compiled SPA at ``/`` if present, else a friendly placeholder."""
    index_file = STATIC_DIR / "index.html"
    if index_file.is_file():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="spa")
        return

    @app.get("/", include_in_schema=False, response_class=HTMLResponse)
    async def _placeholder() -> str:
        return _PLACEHOLDER_HTML


def _build_app(cockpit: Cockpit, *, with_lifespan: bool) -> FastAPI:
    lifespan = _make_lifespan(cockpit) if with_lifespan else None
    app = FastAPI(
        title="queuecockpit",
        summary="Observability dashboard for Python async task queues.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.queuecockpit = cockpit
    app.add_middleware(CorrelationIdMiddleware)
    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api")
    _install_spa(app)
    return app


def _make_lifespan(cockpit: Cockpit) -> Any:
    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await cockpit.start()
        try:
            yield
        finally:
            await cockpit.shutdown()

    return lifespan


def create_app(
    *,
    settings: CockpitSettings | None = None,
    redis_url: str | None = None,
    adapter: Any = None,
    store: Any = None,
    **overrides: Any,
) -> FastAPI:
    """Build a standalone dashboard ASGI app (used by the CLI / uvicorn / Docker).

    ``adapter`` and ``store`` may be injected (e.g. in tests); otherwise they are created
    from ``settings``. The returned app manages its own startup/shutdown via lifespan.
    """
    resolved = _settings_from(settings, redis_url, overrides)
    configure_logging(resolved.log_level, json_logs=resolved.json_logs)
    cockpit = Cockpit(settings=resolved, adapter=adapter, store=store)
    return _build_app(cockpit, with_lifespan=True)


def mount_cockpit(
    app: FastAPI,
    prefix: str = "/cockpit",
    *,
    settings: CockpitSettings | None = None,
    redis_url: str | None = None,
    adapter: Any = None,
    store: Any = None,
    **overrides: Any,
) -> FastAPI:
    """Mount the dashboard onto an existing FastAPI app in one line.

    Example::

        from fastapi import FastAPI
        from queuecockpit import mount_cockpit

        app = FastAPI()
        mount_cockpit(app)  # dashboard served at /cockpit

    The cockpit starts lazily on first request, so it works regardless of how the parent app
    manages its lifespan. It lives for the parent process's lifetime; for explicit cleanup,
    await ``sub_app.state.queuecockpit.shutdown()`` (e.g. from your own lifespan handler).
    """
    resolved = _settings_from(settings, redis_url, overrides)
    cockpit = Cockpit(settings=resolved, adapter=adapter, store=store)
    sub_app = _build_app(cockpit, with_lifespan=False)
    app.mount(prefix.rstrip("/") or "/", sub_app)
    return sub_app
