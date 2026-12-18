from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol._common.protocol_json import from_iso, to_iso
from app.protocol.constant.constant import EventLevel


@dataclass(kw_only=True, frozen=True)
class PartitionEvent(IProtocolDomain):
    """
    Something about a run worth keeping, debug logs stay in the log stream.

    Args:
    ----------
        level (EventLevel):
            Severity.
        code (str):
            Short stable identifier, such as "duplicate_rows", for consumers to filter on.
        message (str):
            Human readable text, the numbers that belong to the event go here, default is "".
        partition (str):
            Partition the event is about as `year=2024/month=12`, "" when it is about the whole run.
        ts (datetime):
            When it happened, timezone-aware, default is now in UTC.

    Methods:
    ----------
        to_row(run_id: str) -> dict[str, Any]:
            The row stored in an events object.
        from_row(row: dict[str, Any]) -> PartitionEvent:
            Rebuild an event from a stored row.

    Raises:
    ----------
        ValueError: The code is empty or the time has no timezone.

    """

    level: EventLevel
    code: str
    message: str = ""
    partition: str = ""
    ts: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if not self.code:
            raise ValueError("PartitionEvent: code cannot be empty")
        if self.ts.tzinfo is None:
            raise ValueError("PartitionEvent: ts must be timezone-aware")

    def to_row(self, run_id: str) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "partition": self.partition,
            "ts": to_iso(self.ts),
            "level": EventLevel(self.level).value,
            "code": self.code,
            "message": self.message,
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> PartitionEvent:
        return cls(
            level=EventLevel(row["level"]),
            code=row["code"],
            message=row["message"] or "",
            partition=row["partition"] or "",
            ts=from_iso(row["ts"]),
        )
