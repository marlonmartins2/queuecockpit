"""Command-line entry point for the standalone dashboard server.

The full implementation (uvicorn launch, Redis URL, history options) lands in a
later milestone; this stub keeps the ``queuecockpit`` console script importable so
``pip install`` produces a working entry point from day one.
"""

from __future__ import annotations

import typer

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="queuecockpit — observability dashboard for Python async task queues.",
)


@app.command()
def serve() -> None:
    """Run the standalone dashboard server."""
    typer.echo("queuecockpit serve is not implemented yet.")
    raise typer.Exit(code=1)


if __name__ == "__main__":  # pragma: no cover
    app()
