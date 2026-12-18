from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol.run.run import Run


@dataclass(kw_only=True, frozen=True)
class RunFile(IProtocolDomain):
    """
    One data file a run wrote, the run keeps the list of them in its files object.

    Args:
    ----------
        run_id (str):
            Run that wrote the file.
        location (str):
            Location of the data file, relative to the vault root.
        partition (str):
            Partition as `year=2024/month=12`, "" for a dataset without partitions.
        rows (int):
            Number of rows in the file.
        bytes (int):
            Size of the file.

    Methods:
    ----------
        to_row() -> dict[str, Any]:
            The row stored in the files object.
        from_row(row: dict[str, Any]) -> RunFile:
            Rebuild a file from a stored row.

    Raises:
    ----------
        ValueError: The run id is malformed or a count is negative.

    """

    run_id: str
    location: str
    partition: str = ""
    rows: int
    bytes: int

    def __post_init__(self) -> None:
        Run(run_id=self.run_id)
        if self.rows < 0 or self.bytes < 0:
            raise ValueError("RunFile: rows and bytes cannot be negative")

    def to_row(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "location": self.location,
            "partition": self.partition,
            "rows": self.rows,
            "bytes": self.bytes,
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> RunFile:
        return cls(
            run_id=row["run_id"],
            location=row["location"],
            partition=row["partition"] or "",
            rows=row["rows"],
            bytes=row["bytes"],
        )
