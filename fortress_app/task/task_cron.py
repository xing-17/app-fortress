from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import ClassVar
from zoneinfo import ZoneInfo

from croniter import croniter


class TaskCron:
    """
    The fire times of a Function Compute cron expression.

    Six fields starting with seconds, UTC unless prefixed with `CRON_TZ=<zone>`, or `@every <n>s|m|h`.

    Args:
    ----------
        expression (str):
            The trigger expression, raises ValueError when it cannot be read.

    Methods:
    ----------
        previous(now) -> datetime:
            The last fire time at or before `now`, in UTC.
        following(now) -> datetime:
            The first fire time after `now`, in UTC.

    Example:
    ----------
        >>> cron = TaskCron("CRON_TZ=Asia/Shanghai 0 45 8 * * *")
        >>> cron.following(datetime(2026, 1, 1, tzinfo=timezone.utc))
        datetime.datetime(2026, 1, 1, 0, 45, tzinfo=datetime.timezone.utc)

    """

    # ---------- Class variables ----------
    _every: ClassVar[re.Pattern[str]] = re.compile(r"^@every\s+(\d+)\s*(s|m|h)$")
    _units: ClassVar[dict[str, int]] = {"s": 1, "m": 60, "h": 3600}

    # ---------- Instance variables ----------
    expression: str
    _zone: ZoneInfo
    _fields: str
    _interval: timedelta | None

    def __init__(
        self,
        expression: str,
    ) -> None:
        self.expression = expression
        self._zone = ZoneInfo("UTC")
        self._fields = expression.strip()
        self._interval = None

        _match: re.Match[str] | None = self._every.match(self._fields)
        if _match is not None:
            self._interval = timedelta(seconds=int(_match.group(1)) * self._units[_match.group(2)])
            if not self._interval:
                raise ValueError(f"interval must be above zero: {expression!r}")
            return

        if self._fields.startswith(("CRON_TZ=", "TZ=")):
            _zone: str
            _zone, _, self._fields = self._fields.partition(" ")
            self._zone = ZoneInfo(_zone.split("=", 1)[1])
        if len(self._fields.split()) != 6 or not croniter.is_valid(
            self._fields,
            second_at_beginning=True,
        ):
            raise ValueError(f"cannot read cron expression {expression!r}")

    # ---------- Public methods ----------
    def previous(
        self,
        now: datetime,
    ) -> datetime:
        # An interval counts from when the trigger was made, which is not known, so it is an estimate
        if self._interval is not None:
            return now - self._interval
        # get_prev is strictly before its start, a fire at `now` counts
        _start: datetime = now.astimezone(self._zone) + timedelta(seconds=1)
        return self._iterator(_start).get_prev(datetime).astimezone(timezone.utc)

    def following(
        self,
        now: datetime,
    ) -> datetime:
        if self._interval is not None:
            return now + self._interval
        return self._iterator(now.astimezone(self._zone)).get_next(datetime).astimezone(timezone.utc)

    # ---------- Private methods ----------
    def _iterator(
        self,
        start: datetime,
    ) -> croniter:
        return croniter(
            self._fields,
            start,
            second_at_beginning=True,
        )
