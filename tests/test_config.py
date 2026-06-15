"""Tests for settings loading and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from queuecockpit.core.config import CockpitSettings


def test_defaults() -> None:
    settings = CockpitSettings()
    assert settings.redis_url == "redis://localhost:6379"
    assert settings.queue_name is None
    assert settings.history_enabled is True
    assert settings.poll_interval_seconds == 5.0


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUEUECOCKPIT_REDIS_URL", "redis://example:6380/2")
    monkeypatch.setenv("QUEUECOCKPIT_POLL_INTERVAL_SECONDS", "1.5")
    monkeypatch.setenv("QUEUECOCKPIT_HISTORY_ENABLED", "false")
    settings = CockpitSettings()
    assert settings.redis_url == "redis://example:6380/2"
    assert settings.poll_interval_seconds == 1.5
    assert settings.history_enabled is False


def test_invalid_poll_interval_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUEUECOCKPIT_POLL_INTERVAL_SECONDS", "0")
    with pytest.raises(ValidationError):
        CockpitSettings()
