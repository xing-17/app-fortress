from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol._common.protocol_json import from_iso, to_iso
from app.protocol.constant.constant import WriteMode
from app.protocol.run.run import Run
from app.protocol.run.run_status import RunStatus


@dataclass(kw_only=True, frozen=True)
class RunRecord(IProtocolDomain):
    """
    State of one run of a dataset, the only mutable metadata, written by the owner of the run.

    Args:
    ----------
        run_id (str):
            Run the record belongs to.
        owner (str):
            Who runs it, a node restart fails the running records of its owner.
        status (RunStatus):
            State of the run.
        mode (WriteMode):
            How the run writes its partitions.
        started_at (datetime):
            When the run started, timezone-aware.
        finished_at (datetime | None):
            When the run stopped, None while running.
        error (str):
            Why the run failed, default is "".
        file_count (int):
            Number of files the run wrote, default is 0.
        row_count (int):
            Number of rows the run wrote, default is 0.

    Methods:
    ----------
        to_rows() -> list[dict[str, Any]]:
            One row, the file holds an array of one object.
        from_rows(rows: list[dict[str, Any]]) -> RunRecord:
            Rebuild a record from its stored rows.

    Raises:
    ----------
        ValueError: The run id is malformed, the owner is empty, a time has no timezone, a count is negative,
            a running record has finished or a stopped one has not, or a failed record has no error.

    """

    run_id: str
    owner: str
    status: RunStatus
    mode: WriteMode
    started_at: datetime
    finished_at: datetime | None = None
    error: str = ""
    file_count: int = 0
    row_count: int = 0

    def __post_init__(self) -> None:
        Run(run_id=self.run_id)
        if not self.owner:
            raise ValueError("RunRecord: owner cannot be empty")

        _started_naive: bool = self.started_at.tzinfo is None
        _finished_naive: bool = self.finished_at is not None and self.finished_at.tzinfo is None
        if _started_naive or _finished_naive:
            raise ValueError("RunRecord: times must be timezone-aware")
        if self.file_count < 0 or self.row_count < 0:
            raise ValueError("RunRecord: counts cannot be negative")

        # A running record has no finish time, every other status has one
        _is_running: bool = self.status == RunStatus.RUNNING
        _has_finished: bool = self.finished_at is not None
        if _is_running == _has_finished:
            _msg: str = (
                f"RunRecord: finished_at is set exactly when the run is not running "
                f"(status={self.status}, finished_at={self.finished_at})"
            )
            raise ValueError(_msg)
        if self.status == RunStatus.FAILED and not self.error:
            raise ValueError("RunRecord: a failed run needs an error")

    def to_rows(self) -> list[dict[str, Any]]:
        _finished_at: str | None = None
        if self.finished_at is not None:
            _finished_at = to_iso(self.finished_at)
        return [
            {
                "run_id": self.run_id,
                "owner": self.owner,
                "status": RunStatus(self.status).value,
                "mode": WriteMode(self.mode).value,
                "started_at": to_iso(self.started_at),
                "finished_at": _finished_at,
                "error": self.error,
                "file_count": self.file_count,
                "row_count": self.row_count,
            }
        ]

    @classmethod
    def from_rows(
        cls,
        rows: list[dict[str, Any]],
    ) -> RunRecord:
        if len(rows) != 1:
            raise ValueError("RunRecord: expected exactly one row")
        _row = rows[0]
        _finished_at: datetime | None = None
        if _row["finished_at"]:
            _finished_at = from_iso(_row["finished_at"])
        return cls(
            run_id=_row["run_id"],
            owner=_row["owner"],
            status=RunStatus(_row["status"]),
            mode=WriteMode(_row["mode"]),
            started_at=from_iso(_row["started_at"]),
            finished_at=_finished_at,
            error=_row["error"] or "",
            file_count=_row["file_count"] or 0,
            row_count=_row["row_count"] or 0,
        )
