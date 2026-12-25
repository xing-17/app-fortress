from __future__ import annotations

from datetime import datetime, tzinfo
from typing import Any, ClassVar


class Shape:
    """
    Values as the pages show them.

    Methods:
    ----------
        local_text(value, zone) -> str:
            Epoch seconds or ISO 8601 text in the display timezone.
        days_ago(value, zone, now=None) -> str:
            "(N DAYS ago)" in calendar days of the display timezone, "" when not a time.
        size(value) / mb(value) / count(value) / duration(value) -> str:
            Bytes, megabytes, a count and seconds, "-" when not a number.

    """

    # ---------- Class variables ----------
    _time_format: ClassVar[str] = "%m-%d %H:%M:%S %Z"

    # ---------- Class methods ----------
    @classmethod
    def local_text(
        cls,
        value: Any,
        zone: tzinfo,
    ) -> str:
        _time: datetime | None = cls._moment(value, zone)
        return "-" if _time is None else _time.strftime(cls._time_format)

    @classmethod
    def days_ago(
        cls,
        value: Any,
        zone: tzinfo,
        now: datetime | None = None,
    ) -> str:
        _time: datetime | None = cls._moment(value, zone)
        if _time is None:
            return ""
        _now: datetime = now or datetime.now(zone)
        _days: int = (_now.astimezone(zone).date() - _time.date()).days
        return f"({_days} DAYS ago)"

    @classmethod
    def size(
        cls,
        value: Any,
    ) -> str:
        if not isinstance(value, (int, float)):
            return "-"
        _size: float = float(value)
        for _unit in ("B", "KB", "MB", "GB"):
            if abs(_size) < 1024:
                return f"{_size:.0f} {_unit}" if _unit == "B" else f"{_size:.1f} {_unit}"
            _size /= 1024
        return f"{_size:.1f} TB"

    @classmethod
    def mb(
        cls,
        value: Any,
    ) -> str:
        return cls.size(value * 1024 * 1024) if isinstance(value, (int, float)) else "-"

    @classmethod
    def count(
        cls,
        value: Any,
    ) -> str:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "-"
        return f"{int(value):,}"

    @classmethod
    def duration(
        cls,
        value: Any,
    ) -> str:
        if not isinstance(value, (int, float)):
            return "-"
        _seconds: int = int(value)
        if _seconds < 60:
            return f"{float(value):.1f}s" if _seconds < 10 else f"{_seconds}s"
        _minutes, _rest = divmod(_seconds, 60)
        if _minutes < 60:
            return f"{_minutes}m {_rest}s"
        return f"{_minutes // 60}h {_minutes % 60}m"

    # ---------- Private methods ----------
    @classmethod
    def _moment(
        cls,
        value: Any,
        zone: tzinfo,
    ) -> datetime | None:
        try:
            if isinstance(value, str):
                _time: datetime = datetime.fromisoformat(value)
                return None if _time.tzinfo is None else _time.astimezone(zone)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return datetime.fromtimestamp(value, tz=zone)
        except (ValueError, OverflowError, OSError):
            return None
        return None
