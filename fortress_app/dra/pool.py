from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field

from fortress_app.dra.errors import DRABusyError
from fortress_app.dra.session import DRASession


@dataclass
class _Slot:
    session: DRASession | None = None
    in_use: int = 0
    last_used: float = 0.0

    # Dropped from the pool while busy,
    # the last user closes it
    retired: bool = False
    ready: threading.Event = field(default_factory=threading.Event)
    error: BaseException | None = None

    # Idle session picked to make room for a build in flight
    evicting: bool = False


class DRAPool:
    """
    Bounded pool of `DRASession`, one per caller.

    A new key evicts the least recently used idle session when the pool is full, and sessions idle longer than
    `max_idle_seconds` are closed on the next lease. A leased session is never evicted, when every session is
    leased a new key gets DRABusyError.

    Args:
    ----------
        factory (Callable[[], DRASession]):
            Builds the session of a new key, outside the pool lock, so a slow build blocks only that key.
        max_sessions (int):
            Sessions held at once.
        max_idle_seconds (float):
            Idle time before a session is closed, 0 disables.
        clock (Callable[[], float]):
            Monotonic seconds, replaceable for tests.

    Methods:
    ----------
        lease(key) -> ContextManager[DRASession]:
            Borrow the session of `key`, built on first use.
        discard(key) -> None:
            Drop the session of a key, the next lease builds a new one.
        reset() -> None:
            Drop every session.
        stats() -> dict[str, int]:
            "sessions" and "busy_sessions".

    """

    # ---------- Instance variables ----------
    _factory: Callable[[], DRASession]
    _max_sessions: int
    _max_idle_seconds: float
    _clock: Callable[[], float]
    _slots: OrderedDict[str, _Slot]
    _lock: threading.Lock

    def __init__(
        self,
        factory: Callable[[], DRASession],
        max_sessions: int,
        max_idle_seconds: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_sessions < 1:
            raise ValueError("max_sessions must be at least 1")
        self._factory = factory
        self._max_sessions = max_sessions
        self._max_idle_seconds = max_idle_seconds
        self._clock = clock
        # Least recently used first
        self._slots = OrderedDict()
        self._lock = threading.Lock()

    # ---------- Public methods ----------
    @contextmanager
    def lease(
        self,
        key: str,
    ) -> Generator[DRASession]:
        _slot: _Slot = self._acquire(key)
        try:
            yield _slot.session
        finally:
            self._release(_slot)

    def discard(
        self,
        key: str,
    ) -> None:
        with self._lock:
            _slot: _Slot | None = self._slots.pop(key, None)
            if _slot is None:
                return
            _slot.retired = True
            _close: bool = not _slot.in_use
        if _close and _slot.session is not None:
            _slot.session.close()

    def reset(self) -> None:
        with self._lock:
            _keys: list[str] = list(self._slots)
        for _key in _keys:
            self.discard(_key)

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "sessions": len(self._slots),
                "busy_sessions": sum(1 for _s in self._slots.values() if _s.in_use),
            }

    # ---------- Private methods ----------
    def _acquire(
        self,
        key: str,
    ) -> _Slot:
        _closing: list[DRASession] = []
        _victim_key: str | None = None
        _victim: _Slot | None = None
        _builder: bool = False
        try:
            with self._lock:
                _now: float = self._clock()
                _closing.extend(self._pop_expired(_now))
                _slot: _Slot | None = self._slots.get(key)
                if _slot is not None:
                    self._slots.move_to_end(key)
                    _slot.in_use += 1
                    _slot.last_used = _now
                else:
                    if sum(1 for _s in self._slots.values() if not _s.evicting) >= self._max_sessions:
                        _victim_key = next(
                            (_k for _k, _s in self._slots.items() if not _s.in_use and not _s.evicting),
                            None,
                        )
                        if _victim_key is None:
                            raise DRABusyError(f"all {self._max_sessions} query sessions are busy")
                        _victim = self._slots[_victim_key]
                        _victim.evicting = True
                    # The slot is taken now, the session is built outside the lock
                    _slot = _Slot(in_use=1, last_used=_now)
                    self._slots[key] = _slot
                    _builder = True
        finally:
            # Closing can be slow, keep it out of the lock
            for _session in _closing:
                _session.close()

        if not _builder:
            _slot.ready.wait()
            if _slot.error is not None:
                raise _slot.error
            return _slot

        try:
            _built: DRASession = self._factory()
        except BaseException as e:
            # A failing build must not cost the pool a healthy session
            with self._lock:
                if self._slots.get(key) is _slot:
                    del self._slots[key]
                if _victim is not None:
                    _victim.evicting = False
                _slot.error = e
            _slot.ready.set()
            raise

        _evicted: DRASession | None = None
        with self._lock:
            _slot.session = _built
            if _victim is not None and self._slots.get(_victim_key) is _victim:
                del self._slots[_victim_key]
                _victim.retired = True
                if not _victim.in_use:
                    _evicted = _victim.session
        _slot.ready.set()
        if _evicted is not None:
            _evicted.close()
        return _slot

    def _release(
        self,
        slot: _Slot,
    ) -> None:
        with self._lock:
            slot.in_use -= 1
            slot.last_used = self._clock()
            _close: bool = slot.retired and not slot.in_use
        if _close and slot.session is not None:
            slot.session.close()

    def _pop_expired(
        self,
        now: float,
    ) -> list[DRASession]:
        if self._max_idle_seconds <= 0:
            return []

        _expired: list[str] = [
            _k
            for _k, _s in self._slots.items()
            if _s.session is not None and not _s.in_use and now - _s.last_used > self._max_idle_seconds
        ]
        return [self._slots.pop(_k).session for _k in _expired]
