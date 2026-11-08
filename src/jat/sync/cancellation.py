"""Thread-safe cancellation coordination for official sync requests."""
from __future__ import annotations

import threading
from concurrent.futures import Executor, Future
from typing import Callable, TypeVar


T = TypeVar("T")


class SyncRequestCancelled(Exception):
    """Raised when a submitted sync worker has not begun its external request."""


class SyncCancellationToken:
    """Serializes cancellation with request submission and network entry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._futures: set[Future[object]] = set()

    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def submit(
        self,
        executor: Executor,
        function: Callable[..., T],
        /,
        *args: object,
        **kwargs: object,
    ) -> Future[T] | None:
        """Submit only while active, atomically with respect to cancel()."""
        with self._lock:
            if self._cancelled:
                return None
            future = executor.submit(function, *args, **kwargs)
            self._futures.add(future)  # type: ignore[arg-type]
            return future

    def begin_request(self) -> bool:
        """Claim an external request; after this returns True it may finish in flight."""
        with self._lock:
            return not self._cancelled

    def forget(self, future: Future[object]) -> None:
        with self._lock:
            self._futures.discard(future)

    def cancel(self) -> None:
        """Prevent future submissions/starts and cancel futures not yet running."""
        with self._lock:
            self._cancelled = True
            for future in tuple(self._futures):
                future.cancel()
