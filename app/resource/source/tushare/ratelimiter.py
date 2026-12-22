from __future__ import annotations

import threading
import time


class RateLimiter:
    """
    Spaces the calls of all threads evenly, at most `per_minute` of them a minute.

    Args:
    ----------
        per_minute (int):
            Calls allowed in a minute, must be at least 1

    Methods:
    ----------
        acquire() -> None:
            Reserve the next call slot and sleep until it comes, safe to call from many threads.

    """

    def __init__(
        self,
        per_minute: int,
    ) -> None:
        if per_minute < 1:
            raise ValueError("per_minute must be at least 1")
        self._interval: float = 60.0 / per_minute
        self._next: float = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            _now: float = time.monotonic()
            _slot: float = max(_now, self._next)
            self._next = _slot + self._interval
        _wait: float = _slot - _now
        if _wait > 0:
            time.sleep(_wait)
