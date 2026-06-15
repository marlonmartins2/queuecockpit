"""Command-line entry point for the standalone dashboard server.

``queuecockpit --redis-url redis://localhost:6379`` builds the standalone app and serves it
with uvicorn. Options can also come from the environment (``QUEUECOCKPIT_*``).
"""

from __future__ import annotations

from typing import Annotated

import typer
import uvicorn

from queuecockpit import __version__
from queuecockpit.api.app import create_app
from queuecockpit.core.config import CockpitSettings

app = typer.Typer(
    add_completion=False,
    help="queuecockpit — observability dashboard for Python async task queues.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"queuecockpit {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def serve(
    ctx: typer.Context,
    redis_url: Annotated[
        str,
        typer.Option(envvar="QUEUECOCKPIT_REDIS_URL", help="Redis URL of the arq instance."),
    ] = "redis://localhost:6379",
    host: Annotated[str, typer.Option(help="Bind host.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", "-p", help="Bind port.")] = 8000,
    queue_name: Annotated[
        str | None, typer.Option(help="arq queue name (defaults to arq:queue).")
    ] = None,
    history_db: Annotated[
        str, typer.Option("--db", help="SQLite history database path.")
    ] = "queuecockpit.sqlite",
    poll_interval: Annotated[
        float, typer.Option(help="History snapshot interval, in seconds.")
    ] = 5.0,
    history: Annotated[
        bool, typer.Option("--history/--no-history", help="Enable history persistence.")
    ] = True,
    log_level: Annotated[str, typer.Option(help="Log level (DEBUG/INFO/WARNING/...).")] = "INFO",
    json_logs: Annotated[
        bool, typer.Option("--json-logs/--text-logs", help="Structured JSON or human logs.")
    ] = True,
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_version_callback, is_eager=True, help="Show version and exit."
        ),
    ] = False,
) -> None:
    """Run the standalone dashboard server."""
    if ctx.invoked_subcommand is not None:
        return
    settings = CockpitSettings(
        redis_url=redis_url,
        queue_name=queue_name,
        history_enabled=history,
        history_db_path=history_db,
        poll_interval_seconds=poll_interval,
        log_level=log_level,
        json_logs=json_logs,
    )
    fastapi_app = create_app(settings=settings)
    typer.echo(
        f"queuecockpit {__version__} → http://{host}:{port}  "
        f"(redis: {redis_url}, history: {'on' if history else 'off'})"
    )
    uvicorn.run(fastapi_app, host=host, port=port, log_level=log_level.lower())


if __name__ == "__main__":  # pragma: no cover
    app()
