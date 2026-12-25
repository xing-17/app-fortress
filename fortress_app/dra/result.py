from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


@dataclass(
    kw_only=True,
    frozen=True,
)
class DRADataResult:
    """
    Result of one query.

    Attributes:
    ----------
        columns (list[str]):
            Column names.
        types (list[str]):
            Column SQL types.
        rows (list[list[Any]]):
            Rows, cut at the row or size cap.
        truncated_by (Literal["rows", "size"] | None):
            Which cap dropped rows, None when none did.
        elapsed_ms (float):
            Wall-clock time of the query.

    """

    columns: list[str]
    types: list[str]
    rows: list[list[Any]]
    truncated_by: Literal["rows", "size"] | None = None
    elapsed_ms: float = 0.0
