from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol.metadata.column_quality import ColumnQuality
from app.protocol.run.run import Run


@dataclass(kw_only=True, frozen=True)
class PartitionHealth(IProtocolDomain):
    """
    Health of one data file of a partition, stored one to one beside it.

    The counts cover the business columns only, neither the partition columns nor the reserved ones.

    Args:
    ----------
        location (str):
            Location of the data file, relative to the vault root.
        run_id (str):
            Run that wrote the file.
        rows (int):
            Number of rows in the file.
        bytes (int):
            Size of the file.
        sha256 (str):
            SHA256 of the file content.
        definition_hash (str):
            Hash of the definition the file was written under.
        complete_rows (int):
            Rows without a null.
        duplicate_rows (int):
            Rows that have an identical row, every row of such a group counts.
        columns (list[ColumnQuality]):
            Counts per column, kept sorted by name.

    Methods:
    ----------
        to_rows() -> list[dict[str, Any]]:
            One row per column, the file level fields repeat on every row.
        from_rows(rows: list[dict[str, Any]]) -> PartitionHealth:
            Rebuild a health from its stored rows.

    Raises:
    ----------
        ValueError: The run id is malformed, a count is negative, a count exceeds the rows of the file,
            or there is no column.

    """

    location: str
    run_id: str
    rows: int
    bytes: int
    sha256: str
    definition_hash: str
    complete_rows: int = 0
    duplicate_rows: int = 0
    columns: list[ColumnQuality] = field(default_factory=list)

    def __post_init__(self) -> None:
        Run(run_id=self.run_id)
        if min(self.rows, self.bytes, self.complete_rows, self.duplicate_rows) < 0:
            raise ValueError("PartitionHealth: counts cannot be negative")
        if max(self.complete_rows, self.duplicate_rows) > self.rows:
            raise ValueError("PartitionHealth: quality cannot count more rows than the file has")
        if not self.columns:
            raise ValueError("PartitionHealth: a health needs at least one column")
        object.__setattr__(self, "columns", sorted(self.columns, key=lambda c: c.name))

    def to_rows(self) -> list[dict[str, Any]]:
        _head = {
            "location": self.location,
            "run_id": self.run_id,
            "rows": self.rows,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "definition_hash": self.definition_hash,
            "complete_rows": self.complete_rows,
            "duplicate_rows": self.duplicate_rows,
        }
        return [
            {
                **_head,
                "column": _c.name,
                "dtype": _c.dtype,
                "null_count": _c.null_count,
                "unique_count": _c.unique_count,
            }
            for _c in self.columns
        ]

    @classmethod
    def from_rows(cls, rows: list[dict[str, Any]]) -> PartitionHealth:
        if not rows:
            raise ValueError("PartitionHealth: no rows")
        _head = rows[0]
        return cls(
            location=_head["location"],
            run_id=_head["run_id"],
            rows=_head["rows"],
            bytes=_head["bytes"],
            sha256=_head["sha256"],
            definition_hash=_head["definition_hash"],
            complete_rows=_head["complete_rows"],
            duplicate_rows=_head["duplicate_rows"],
            columns=[
                ColumnQuality(
                    name=_r["column"],
                    dtype=_r["dtype"],
                    null_count=_r["null_count"],
                    unique_count=_r["unique_count"],
                )
                for _r in rows
            ],
        )
