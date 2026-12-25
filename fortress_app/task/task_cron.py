from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import ClassVar
from zoneinfo import ZoneInfo

from croniter import croniter


class TaskCron:
    """
    The fire times of a cron expression of Function Compute or EventBridge Scheduler.

    Function Compute: six fields starting with seconds, or `@every <n>s|m|h`, a `CRON_TZ=<zone>` prefix
    wins over `zone`. EventBridge Scheduler: `cron(minute hour day-of-month month day-of-week *)`.

    Args:
    ----------
        expression (str):
            The schedule expression, raises ValueError when it cannot be read.
        zone (str):
            IANA zone the expression is read in.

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
    _aws: ClassVar[re.Pattern[str]] = re.compile(r"^cron\((.*)\)$")
    # A day of week number, not the step after `/` or the week after `#`
    _weekday: ClassVar[re.Pattern[str]] = re.compile(r"(?<![#/\d])\d+")

    # ---------- Instance variables ----------
    expression: str
    _zone: ZoneInfo
    _fields: str
    _seconds: bool
    _interval: timedelta | None

    def __init__(
        self,
        expression: str,
        zone: str = "UTC",
    ) -> None:
        self.expression = expression
        self._zone = ZoneInfo(zone)
        self._fields = expression.strip()
        self._seconds = True
        self._interval = None

        _scheduler: re.Match[str] | None = self._aws.match(self._fields)
        if _scheduler is not None:
            self._fields = self._from_scheduler(_scheduler.group(1))
            self._seconds = False
            if not croniter.is_valid(self._fields):
                raise ValueError(f"cannot read cron expression {expression!r}")
            return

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
            second_at_beginning=self._seconds,
        )

    def _from_scheduler(
        self,
        body: str,
    ) -> str:
        """The five fields of croniter; EventBridge counts the week from 1 = Sunday and writes `?` for any."""
        _parts: list[str] = body.split()
        if len(_parts) != 6 or _parts[5] != "*":
            raise ValueError(f"cannot read cron expression {self.expression!r}, the year must be `*`")
        _minute, _hour, _day, _month, _week = _parts[:5]
        _week = self._weekday.sub(lambda _m: str(int(_m.group()) - 1), _week)
        return " ".join([_minute, _hour, _day.replace("?", "*"), _month, _week.replace("?", "*")])
