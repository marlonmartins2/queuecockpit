"""Tests for the Typer CLI (uvicorn is patched so no server actually starts)."""

from __future__ import annotations

from typing import Any

import pytest
from typer.testing import CliRunner

from queuecockpit.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "queuecockpit" in result.stdout


def test_help_lists_options() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "--redis-url" in result.stdout
    assert "--no-history" in result.stdout


def test_serve_builds_app_and_runs_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_run(application: Any, **kwargs: Any) -> None:
        captured["app"] = application
        captured.update(kwargs)

    monkeypatch.setattr("queuecockpit.cli.uvicorn.run", fake_run)

    result = runner.invoke(
        app,
        [
            "--redis-url",
            "redis://example:6380/1",
            "--host",
            "0.0.0.0",
            "--port",
            "9100",
            "--no-history",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured["host"] == "0.0.0.0"
    assert captured["port"] == 9100
    assert captured["app"] is not None
    # the standalone app exposes a lazily-started cockpit configured from the CLI flags
    cockpit = captured["app"].state.queuecockpit
    assert cockpit.settings.redis_url == "redis://example:6380/1"
    assert cockpit.settings.history_enabled is False


def test_invalid_poll_interval_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("queuecockpit.cli.uvicorn.run", lambda *a, **k: None)
    result = runner.invoke(app, ["--poll-interval", "0"])
    assert result.exit_code != 0
