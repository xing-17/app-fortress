from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

_ISO = "%Y-%m-%dT%H:%M:%S.%fZ"
_SCALARS = (str, int, float, bool, type(None))

# Intended to decouple with other modules,
# Since protocol need to be shared between different projects


# Fixed width ISO-8601 in UTC, such as 2024-01-02T03:04:05.000000Z
def to_iso(value: datetime) -> str:
    if value.tzinfo is None:
        _msg: str = "protocol_json: time must be timezone-aware"
        raise ValueError(_msg)
    _dt: datetime = value.astimezone(timezone.utc)
    return _dt.strftime(_ISO)


def from_iso(value: str) -> datetime:
    _dt: datetime = datetime.strptime(value, _ISO)
    return _dt.replace(tzinfo=timezone.utc)


# Every metadata file is an array of objects that hold scalars only
def dump_rows(rows: list[dict[str, Any]]) -> bytes:
    for _row in rows:
        _bad = [_k for _k, _v in _row.items() if not isinstance(_v, _SCALARS)]
        if _bad:
            raise ValueError(f"protocol_json: non-scalar values in {_bad}")
    return json.dumps(
        rows, 
        ensure_ascii=False,
    ).encode("utf-8")


def load_rows(data: bytes) -> list[dict[str, Any]]:
    _rows = json.loads(data.decode("utf-8"))
    if not isinstance(_rows, list) or not all(isinstance(_r, dict) for _r in _rows):
        _msg = f"protocol_json: expected an array of objects, got {_rows!r}"
        raise ValueError(_msg)
    return _rows
