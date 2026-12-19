from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from app.protocol._common.protocol_domain import IProtocolDomain

_RUN_ID_PATTERN = re.compile(r"^(\d{8}T\d{6}Z)-[0-9a-f]{8}$")
_RUN_TIME_FORMAT = "%Y%m%dT%H%M%SZ"


@dataclass(kw_only=True, frozen=True)
class Run(IProtocolDomain):
    """
    One fetch of a dataset, identified by its run id.

    The run id is `YYYYMMDDTHHMMSSZ-<8 hex>` in UTC, string order is time order.
    The start time is the time the run id carries, so a retry that reuses the run id
    stamps the same values as the first attempt.

    Args:
    ----------
        run_id (str):
            Run id, from `Run.new` or an earlier run.

    Attributes:
    ----------
        run_datetime (datetime):
            Start time in UTC, to the second.
        day (str):
            `YYYY-MM-DD` of the start time, the folder the run record lives in.

    Methods:
    ----------
        new(now: datetime | None = None) -> Run:
            Start a new run, `now` must be timezone-aware, default is now in UTC.

    Raises:
    ----------
        ValueError: The run id is malformed.

    """

    run_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or _RUN_ID_PATTERN.match(self.run_id) is None:
            _msg: str = f"Run: invalid run id {self.run_id!r}"
            raise ValueError(_msg)

    @classmethod
    def new(cls, now: datetime | None = None) -> Run:
        _now = now or datetime.now(timezone.utc)
        if _now.tzinfo is None:
            _msg: str = "Run: run time must be timezone-aware"
            raise ValueError(_msg)

        _dt: str = _now.astimezone(timezone.utc).strftime(_RUN_TIME_FORMAT)
        return cls(run_id=f"{_dt}-{secrets.token_hex(4)}")

    @property
    def run_datetime(self) -> datetime:
        _stamp: str = self.run_id.split("-", 1)[0]
        _dt: datetime = datetime.strptime(_stamp, _RUN_TIME_FORMAT)
        return _dt.replace(tzinfo=timezone.utc)

    @property
    def day(self) -> str:
        return self.run_datetime.strftime("%Y-%m-%d")
