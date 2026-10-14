from __future__ import annotations

from pathlib import Path

import pytest

from jat.executor import operation


def test_diagnostic_storage_failure_does_not_fail_completed_work(tmp_path: Path, monkeypatch) -> None:
    def fail(*_args: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr("jat.executor.diagnostics.collector.save_report", fail)
    with operation(feature="progress", name="sync", directory=tmp_path) as batch:
        batch.completed = 1

    assert not batch.saved
    assert batch.status == "success"
