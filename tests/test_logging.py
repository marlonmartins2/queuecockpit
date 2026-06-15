"""Tests for structured logging and correlation-id propagation."""

from __future__ import annotations

import json
import logging

from queuecockpit.core.logging import (
    JsonFormatter,
    configure_logging,
    correlation_context,
    get_correlation_id,
    new_correlation_id,
)


def _format(record_factory_kwargs: dict[str, object]) -> dict[str, object]:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="queuecockpit.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="hello %s",
        args=("world",),
        exc_info=None,
    )
    for key, value in record_factory_kwargs.items():
        setattr(record, key, value)
    return json.loads(formatter.format(record))


def test_json_formatter_emits_core_fields() -> None:
    payload = _format({})
    assert payload["level"] == "INFO"
    assert payload["logger"] == "queuecockpit.test"
    assert payload["message"] == "hello world"
    assert "timestamp" in payload


def test_json_formatter_includes_extras() -> None:
    payload = _format({"job_id": "abc123"})
    assert payload["job_id"] == "abc123"


def test_correlation_id_appears_when_bound() -> None:
    with correlation_context("fixed-id") as cid:
        assert cid == "fixed-id"
        assert get_correlation_id() == "fixed-id"
        payload = _format({})
        assert payload["correlation_id"] == "fixed-id"
    # restored after the block
    assert get_correlation_id() is None


def test_new_correlation_id_is_unique() -> None:
    a = new_correlation_id()
    b = new_correlation_id()
    assert a != b
    assert get_correlation_id() == b


def test_configure_logging_installs_single_handler() -> None:
    configure_logging("DEBUG", json_logs=True)
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonFormatter)
    assert root.level == logging.DEBUG
