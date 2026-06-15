"""The TaskIQ adapter is a documented, not-yet-implemented extension point."""

from __future__ import annotations

import pytest

from queuecockpit.adapters.taskiq_adapter import TaskIQAdapter


def test_taskiq_adapter_is_not_implemented() -> None:
    assert TaskIQAdapter.name == "taskiq"
    with pytest.raises(NotImplementedError):
        TaskIQAdapter()
