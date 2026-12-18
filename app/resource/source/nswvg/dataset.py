from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, ClassVar

import polars as pl

from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.constant.sourceprovider import SourceProvider
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.asset.asset_write import AssetWrite
from app.protocol.constant.constant import WriteMode
from app.protocol.metadata.partition_health import PartitionHealth
from app.protocol.run.run import Run
from app.resource.source._common._dataset import BaseDataset
from app.resource.source.nswvg.provision import NSWVGProvisionItem, NSWVGProvisionKind


class NSWVGRunMode(StrEnum):
    """
    Run mode of an NSW VG dataset.

    Members:
    -----------
        DELTA:
            Process only the provision items whose partitions are not written yet.
        FULL:
            Process every provision item.

    """

    DELTA = "delta"
    FULL = "full"


@dataclass(kw_only=True)
class NSWVGDataset(BaseDataset):
    """
    Base class for NSW VG PSI datasets, constructed via `NSWVGSource.dataset()`

    One provision item is one partition. A run processes the items one by one and writes each of them, so memory
    holds one item at a time and a failed item keeps the data already written. `run` takes
    `{"mode": "delta"}` (default) for the items whose partitions are not written yet, or `{"mode": "full"}`
    for every item, which replaces the partitions written before.

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.NSWVG
        name (str):
            Dataset name, declared by the subclass
        partitions (list[str]):
            Partition keys of the dataset, declared by the subclass
        frequency (FrequencyOption):
            Update frequency, default is FrequencyOption.WEEK
        write_mode (WriteMode):
            Fixed to WriteMode.OVERWRITE, a full run replaces the partitions
        description (str):
            Dataset description, default is ""
        provision_kind (NSWVGProvisionKind):
            Kind of provision items the dataset accepts, declared by the subclass
        provision_path (Path):
            Provision directory of the dataset, created when missing
        log_stream (LogStream):
            Log stream shared by the source

    Methods:
    ----------
        list_provision_items() -> list[NSWVGProvisionItem]:
            List the provision items of `provision_kind` sorted by key, invalid directories are skipped with a warning.
        discover(mode: NSWVGRunMode = NSWVGRunMode.DELTA, existing: list[dict[str, str]] | None = None) -> list[NSWVGProvisionItem]:
            Delta mode returns the items whose partitions are not in `existing`, full mode returns every item.
        fetch(params: dict | None = None) -> pl.DataFrame:
            Read the provision item named by `params["key"]`.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Cast the columns to their types, values that fail to parse are set null with a warning.
        run(params: dict | None = None, run: Run | None = None) -> RunRecord:
            Inherited, the items are fetched, transformed and written one by one. Every item is tried, a run
            with failed items fails after the last one with the keys of the failures.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.NSWVG
    write_mode: ClassVar[WriteMode] = WriteMode.OVERWRITE
    frequency: ClassVar[FrequencyOption] = FrequencyOption.WEEK
    provision_kind: ClassVar[NSWVGProvisionKind]
    # [Inherited] name: ClassVar[str] = ?
    # [Inherited] partitions: ClassVar[str] = ?
    # [Inherited] description: ClassVar[str] = ""

    # Enforced instance variables
    # [Inherited] log_stream: LogStream
    provision_path: Path

    def __post_init__(self) -> None:
        _path: Path = Path(self.provision_path).expanduser().resolve()
        _path.mkdir(
            parents=True,
            exist_ok=True,
        )
        self.provision_path = _path

    def list_provision_items(self) -> list[NSWVGProvisionItem]:
        _provs: list[NSWVGProvisionItem] = []
        for _dir in self.provision_path.iterdir():
            if not _dir.is_dir():
                continue
            try:
                _item = NSWVGProvisionItem(path=_dir)
            except Exception as e:
                self.log_stream.warning(f"Failed to add provision item for '{_dir}': {e}")
                continue
            if _item.kind != self.provision_kind:
                _msg: str = f"Skip '{_dir.name}': kind '{_item.kind}' is not '{self.provision_kind}'"
                self.log_stream.warning(_msg)
                continue
            _provs.append(_item)
        return sorted(_provs, key=lambda _f: _f.key)

    def discover(
        self,
        mode: NSWVGRunMode = NSWVGRunMode.DELTA,
        existing: list[dict[str, str]] | None = None,
    ) -> list[NSWVGProvisionItem]:
        self.log_stream.info(f"Discovering provision items in mode '{mode}'")
        _provs: list[NSWVGProvisionItem] = self.list_provision_items()
        if mode == NSWVGRunMode.FULL:
            self.log_stream.info(f"Running in FULL, returning {len(_provs)} items.")
            return _provs

        _delta: list[NSWVGProvisionItem] = []
        for _p in _provs:
            if _p.partitions not in (existing or []):
                _delta.append(_p)
        self.log_stream.info(f"Running in DELTA, returning {len(_delta)} items.")
        return _delta

    def _parse_mode(
        self,
        mode: NSWVGRunMode | str | None = None,
    ) -> NSWVGRunMode:
        if mode is None:
            return NSWVGRunMode.DELTA
        try:
            return NSWVGRunMode(mode.lower() if isinstance(mode, str) else mode)
        except ValueError:
            _msg: str = f"Unknown run mode '{mode}', expected 'delta' or 'full'."
            raise ValueError(_msg) from None

    def fetch(
        self,
        params: dict[str, Any] | None = None,
    ) -> pl.DataFrame:
        _key: str | None = (params or {}).get("key")
        if not _key or Path(_key).name != _key:
            _msg: str = "Param 'key' must be the name of a provision item."
            raise ValueError(_msg)
        _item_path: Path = self.provision_path / _key
        _item = NSWVGProvisionItem(path=_item_path)
        return _item.read()

    def _execute(
        self,
        writer: AssetWrite,
        run: Run,
        params: dict[str, Any] | None,
    ) -> list[PartitionHealth]:
        _mode: NSWVGRunMode = self._parse_mode((params or {}).get("mode"))
        _written: list[str] = self.asset_read().list_files()
        _existing: list[dict[str, str]] = [AssetLayoutParse.parse(_loc).partitions for _loc in _written]
        _items: list[NSWVGProvisionItem] = self.discover(mode=_mode, existing=_existing)

        # Each item is a partition of its own, so one run writes a partition once
        _healths: list[PartitionHealth] = []
        _failed: list[str] = []
        for _item in _items:
            try:
                _df: pl.DataFrame = self.transform(self.fetch({"key": _item.key}))
                _healths.extend(writer.write(_df, run, self.write_mode))
                self.log_stream.info(f"Item '{_item.key}' processed OK.")
            except Exception as e:
                _failed.append(_item.key)
                _partition: str = "/".join(f"{_k}={_v}" for _k, _v in (_item.partitions or {}).items())
                self.log_stream.error(
                    f"Item '{_item.key}' failed: {e}",
                    metadata={"code": "item_failed", "partition": _partition},
                )
        if _failed:
            _msg: str = f"{len(_failed)} of {len(_items)} items failed: {sorted(_failed)}"
            raise RuntimeError(_msg)
        return _healths

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        _res: pl.DataFrame = df.with_columns(
            pl.col("sale_counter").cast(
                pl.Int32,
                strict=False,
            ),
            pl.col("download_time").str.strptime(
                pl.Datetime("us"),
                "%Y%m%d %H:%M",
                strict=False,
            ),
            pl.col("area", "purchase_price", "interest_of_sale").cast(
                pl.Float64,
                strict=False,
            ),
            pl.col("contract_date", "settlement_date").str.strptime(
                pl.Date,
                "%Y%m%d",
                strict=False,
            ),
        )
        for _col in _res.columns:
            _lost: int = _res[_col].null_count() - df[_col].null_count()
            if _lost > 0:
                _msg: str = f"{_lost} unparsable values of '{_col}' set null"
                self.log_stream.warning(_msg)
        return _res
