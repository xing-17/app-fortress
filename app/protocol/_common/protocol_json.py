from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

_ISO = "%Y-%m-%dT%H:%M:%S.%fZ"
_SCALARS = (str, int, float, bool, type(None))


# Fixed width ISO-8601 in UTC, such as 2024-01-02T03:04:05.000000Z
def to_iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("protocol_json: time must be timezone-aware")
    return value.astimezone(timezone.utc).strftime(_ISO)


def from_iso(value: str) -> datetime:
    return datetime.strptime(value, _ISO).replace(tzinfo=timezone.utc)


# Every metadata file is an array of objects that hold scalars only
def dump_rows(rows: list[dict[str, Any]]) -> bytes:
    for _row in rows:
        _bad = [_k for _k, _v in _row.items() if not isinstance(_v, _SCALARS)]
        if _bad:
            raise ValueError(f"protocol_json: non-scalar values in {_bad}")
    return json.dumps(rows, ensure_ascii=False).encode("utf-8")


def load_rows(data: bytes) -> list[dict[str, Any]]:
    _rows = json.loads(data.decode("utf-8"))
    if not isinstance(_rows, list) or not all(isinstance(_r, dict) for _r in _rows):
        raise ValueError("protocol_json: expected an array of objects")
    return _rows
