from __future__ import annotations

import zoneinfo
from zoneinfo import ZoneInfo

from app.internal.abstract.utility import IAbstractUtility


class ITimezone(IAbstractUtility):
    """
    Timezone Utility for timezone resolution and management.

    Methods:
    ----------
        resolve(value: ZoneInfo | str | None = None) -> ZoneInfo:
            Resolve the given value to a ZoneInfo object, None means UTC.

    Raises:
    ----------
        ValueError:
            When a string is not a known timezone name
        TypeError:
            When the value is neither a ZoneInfo, a string nor None

    """

    default: ZoneInfo = ZoneInfo("UTC")

    @staticmethod
    def resolve(value: ZoneInfo | str | None = None) -> ZoneInfo:
        if isinstance(value, ZoneInfo):
            return value
        if isinstance(value, str):
            try:
                return ZoneInfo(value)
            except (zoneinfo.ZoneInfoNotFoundError, ValueError) as e:
                _msg: str = f"ITimezone: unknown timezone: {value!r}"
                raise ValueError(_msg) from e
        if value is None:
            return ITimezone.default
        raise TypeError(f"ITimezone: can not resolve: {type(value)}")
