from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from app.internal.abstract.domain import IAbstractDomain


@dataclass(kw_only=True, frozen=True)
class DRAColumnDefinition(IAbstractDomain):
    """
    Definition of a column in a dataset

    Attributes:
    ----------
        name (str):
            Column name
        type (str):
            Column SQL type
        nullable (bool):
            Whether the column is nullable, default is True

    """

    name: str
    type: str
    nullable: bool = True


@dataclass(kw_only=True, frozen=True)
class DRADefinitionResult(IAbstractDomain):
    """
    Live schema of a dataset, taken from the query engine

    Attributes:
    ----------
        dataset (str):
            Dataset name
        columns (list[DRAColumnDefinition]):
            Columns, partition keys included
        partitions (list[str]):
            Partition key names, default is []

    """

    dataset: str
    columns: list[DRAColumnDefinition]
    partitions: list[str] = field(default_factory=list)


@dataclass(kw_only=True, frozen=True)
class DRADataResult(IAbstractDomain):
    """
    Result of one query

    Attributes:
    ----------
        columns (list[str]):
            Column names
        types (list[str]):
            Column SQL types
        rows (list[list[Any]]):
            Rows, cut at the row or size cap
        truncated (bool):
            Whether rows were dropped by a cap, default is False
        truncated_by (Literal["rows", "size"] | None):
            Which cap was hit, default is None
        elapsed_ms (float):
            Wall-clock time of the query, default is 0.0

    """

    columns: list[str]
    types: list[str]
    rows: list[list[Any]]
    truncated: bool = False
    truncated_by: Literal["rows", "size"] | None = None
    elapsed_ms: float = 0.0
