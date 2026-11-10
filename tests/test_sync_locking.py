from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from jat.sync.locking import SyncAlreadyRunning, sync_execution_lock


def test_sync_execution_lock_serializes_threads(tmp_path: Path):
    lock_path = tmp_path / "business.sqlite3.sync.lock"
    first_entered = threading.Event()
    release_first = threading.Event()
    second_entered = threading.Event()

    def first():
        with sync_execution_lock(lock_path):
            first_entered.set()
            assert release_first.wait(timeout=2)

    def second():
        assert first_entered.wait(timeout=2)
        with sync_execution_lock(lock_path):
            second_entered.set()

    left = threading.Thread(target=first)
    right = threading.Thread(target=second)
    left.start()
    right.start()
    assert first_entered.wait(timeout=2)
    time.sleep(0.05)
    assert not second_entered.is_set()
    release_first.set()
    left.join(timeout=2)
    right.join(timeout=2)
    assert second_entered.is_set()


def test_nonblocking_sync_lock_rejects_duplicate_run(tmp_path: Path):
    lock_path = tmp_path / "business.sqlite3.sync.lock"
    with sync_execution_lock(lock_path):
        with pytest.raises(SyncAlreadyRunning):
            with sync_execution_lock(lock_path, wait=False):
                pass
