"""Smoke tests guaranteeing the package imports and exposes a sane version."""

from __future__ import annotations

import queuecockpit


def test_version_is_a_semver_like_string() -> None:
    assert isinstance(queuecockpit.__version__, str)
    assert queuecockpit.__version__.count(".") >= 1


def test_cli_app_is_importable() -> None:
    from queuecockpit.cli import app

    assert app is not None
