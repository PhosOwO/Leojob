"""Cross-thread and cross-process file locks for serialized sync operations."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}


class SyncAlreadyRunning(RuntimeError):
    pass


def _thread_lock(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        return _THREAD_LOCKS.setdefault(key, threading.RLock())


@contextmanager
def sync_execution_lock(lock_path: Path, *, wait: bool = True) -> Iterator[None]:
    """Serialize a whole sync run; lock files are stable, empty sidecars."""
    path = Path(os.path.abspath(Path(lock_path).expanduser()))
    path.parent.mkdir(parents=True, exist_ok=True)
    thread_lock = _thread_lock(path)
    acquired_thread = thread_lock.acquire(blocking=wait)
    if not acquired_thread:
        raise SyncAlreadyRunning("A sync operation is already running.")
    try:
        handle = path.open("a+b")
        kind: str | None = None
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
                kind = "windows"
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
                kind = "posix"
            yield
        except OSError as exc:
            if not wait:
                raise SyncAlreadyRunning("A sync operation is already running.") from exc
            raise
        finally:
            try:
                if kind == "windows":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                elif kind == "posix":
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()
    finally:
        thread_lock.release()
