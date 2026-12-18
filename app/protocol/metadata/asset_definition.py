from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol.metadata.column_definition import ColumnDefinition
from app.protocol.run.run import Run


@dataclass(kw_only=True, frozen=True)
class AssetDefinition(IProtocolDomain):
    """
    Schema and column definition of a dataset, a new version is written only when it changes.

    The hash covers the column names and types, the partition keys and the frequency.
    Descriptions and units are documentation and change no hash, so the ones a version stores are
    the ones it was created with. Reserved `_frts_` columns are not listed, the protocol adds them to every file.

    Args:
    ----------
        source (str):
            Source name.
        dataset (str):
            Dataset name.
        run_id (str):
            Run that wrote this version.
        columns (list[ColumnDefinition]):
            Columns, kept sorted by name.
        description (str):
            What the dataset is, default is "".
        frequency (str):
            Update frequency, default is "".
        partitions (list[str]):
            Partition keys in location order, default is [].

    Attributes:
    ----------
        definition_hash (str):
            SHA256 of the sorted (name, dtype) pairs, the partition keys and the frequency.
        hash8 (str):
            First 8 characters of the definition hash, part of the file name of a version.

    Methods:
    ----------
        to_rows() -> list[dict[str, Any]]:
            One row per column, the dataset level fields repeat on every row, `partitions` is "year,month".
        from_rows(rows: list[dict[str, Any]]) -> AssetDefinition:
            Rebuild a definition from its stored rows.

    Raises:
    ----------
        ValueError: There is no column or a column name repeats.

    """

    source: str
    dataset: str
    run_id: str
    columns: list[ColumnDefinition]
    description: str = ""
    frequency: str = ""
    partitions: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        Run(run_id=self.run_id)
        _names = [c.name for c in self.columns]
        if not _names:
            raise ValueError("AssetDefinition: a definition needs at least one column")
        if len(set(_names)) != len(_names):
            raise ValueError("AssetDefinition: column names must be unique")
        object.__setattr__(self, "columns", sorted(self.columns, key=lambda c: c.name))

    @property
    def definition_hash(self) -> str:
        _value = {
            "columns": [[c.name, c.dtype] for c in self.columns],
            "partitions": self.partitions,
            "frequency": self.frequency,
        }
        return hashlib.sha256(json.dumps(_value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    @property
    def hash8(self) -> str:
        return self.definition_hash[:8]

    def to_rows(self) -> list[dict[str, Any]]:
        _head = {
            "run_id": self.run_id,
            "definition_hash": self.definition_hash,
            "source": self.source,
            "dataset": self.dataset,
            "dataset_description": self.description,
            "frequency": self.frequency,
            "partitions": ",".join(self.partitions),
        }
        return [
            {**_head, "name": _c.name, "dtype": _c.dtype, "description": _c.description, "unit": _c.unit}
            for _c in self.columns
        ]

    @classmethod
    def from_rows(cls, rows: list[dict[str, Any]]) -> AssetDefinition:
        if not rows:
            raise ValueError("AssetDefinition: no rows")
        _head = rows[0]
        return cls(
            source=_head["source"],
            dataset=_head["dataset"],
            run_id=_head["run_id"],
            description=_head["dataset_description"] or "",
            frequency=_head["frequency"] or "",
            partitions=[_p for _p in (_head["partitions"] or "").split(",") if _p],
            columns=[
                ColumnDefinition(
                    name=_r["name"],
                    dtype=_r["dtype"],
                    description=_r["description"] or "",
                    unit=_r["unit"] or "",
                )
                for _r in rows
            ],
        )
