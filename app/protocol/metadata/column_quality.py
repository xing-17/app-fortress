from __future__ import annotations

from dataclasses import dataclass

from app.protocol._common.protocol_domain import IProtocolDomain


@dataclass(kw_only=True, frozen=True)
class ColumnQuality(IProtocolDomain):
    """
    Quality counts of one column of a data file, rates and flags follow from them and the row count.

    Args:
    ----------
        name (str):
            Name of the column.
        dtype (str):
            Data type of the column.
        null_count (int):
            Number of nulls.
        unique_count (int):
            Number of distinct values, a null counts as one value.

    Raises:
    ----------
        ValueError: A count is negative.

    """

    name: str
    dtype: str
    null_count: int = 0
    unique_count: int = 0

    def __post_init__(self) -> None:
        if self.null_count < 0 or self.unique_count < 0:
            raise ValueError("ColumnQuality: counts cannot be negative")
