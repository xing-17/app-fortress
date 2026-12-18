from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from app.internal.abstract.domain import IAbstractDomain
from app.internal.util.clock import IClock


@dataclass(kw_only=True)
class TushareSession(IAbstractDomain):
    """
    Tushare session management class.

    Attributes:
    ----------
        key (str):
            Tushare API token.
        ttl_hours (float):
            Connection time-to-live in hours. Must be greater than 0.
        connect_at (float | None):
            Timestamp when the session was last connected.
        expire_at (float | None):
            Timestamp when the session will expire.
        api (Any | None):
            Tushare API instance, if connected.

    Args:
    ----------
        key (str):
            Tushare API token.
        ttl_hours (float):
            Connection time-to-live in hours. Must be greater than 0.

    Methods:
    ----------
        is_expired() -> bool:
            Checks if the current session is expired.
        connect() -> Any:
            Establishes a connection to the Tushare API.

    """

    key: str = field(repr=False)
    ttl_hours: float
    _ttl_margin: float = field(
        default=60,
        init=False,
        repr=False,
        compare=False,
    )
    _ttl_seconds: float | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    _connect_at: float | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    _expire_at: float | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    _api: Any | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    _lock: threading.RLock = field(
        default_factory=threading.RLock,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("key must not be empty")
        if self.ttl_hours <= 0:
            raise ValueError("ttl_hours must be greater than 0")
        self._ttl_seconds = self.ttl_hours * 3600

    def is_expired(self) -> bool:
        if self._connect_at is None:
            return True
        if self._expire_at is None:
            return True
        _current: float = IClock.current_timestamp(timezone="UTC")
        return _current >= self._expire_at

    def connect(self) -> Any:
        try:
            import tushare  # optional extra: keeps FC packages light when unused
        except ImportError as _e:
            _msg: str = "tushare is not installed; run: pip install 'app-fortress[tushare]'"
            raise ImportError(_msg) from _e
        with self._lock:
            self._api = tushare.pro_api(self.key)
            self._connect_at: float = IClock.current_timestamp(timezone="UTC")
            self._expire_at: float = self._connect_at + self._ttl_seconds - self._ttl_margin
            return self._api

    @property
    def api(self) -> Any:
        if self._api is None or self.is_expired():
            with self._lock:
                if self._api is None or self.is_expired():
                    self.connect()
        return self._api

    @property
    def connect_at(self) -> float | None:
        return self._connect_at

    @property
    def expire_at(self) -> float | None:
        return self._expire_at
