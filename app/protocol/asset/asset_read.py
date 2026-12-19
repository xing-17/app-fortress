from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import polars as pl

from app.protocol._common.protocol_json import load_rows
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.constant.constant import Tier
from app.protocol.metadata.partition_event import PartitionEvent
from app.protocol.metadata.partition_health import PartitionHealth
from app.protocol.run.run_file import RunFile
from app.protocol.run.run_record import RunRecord
from app.protocol.run.run_status import RunStatus
from app.protocol.storage.storage import Storage

_DEFAULT_DAYS = 7


class AssetRead:
    """
    Reads one tier of one dataset.

    Reading the origin tier lists the partitions folder once and reads every parquet file in it, it opens neither
    health nor definition and relies on no reserved column. Rows are not deduplicated, a file of a failed
    run or of an overwrite that did not finish deleting is read like any other.

    Reading the compact tier reads exactly the files of its snapshot, never the folder, because the files of a
    compact run that is unfinished or superseded sit there too. The rows are those origin had when the snapshot
    was made, and the partition columns are real columns of the files, not parts of the location.

    Args:
    ----------
        storage (Storage):
            Where the vault is.
        layout (AssetLayout):
            AssetLayout of the dataset, origin or compact.
        partitions (list[str]):
            Partition keys of the dataset in location order, default is [].
            With them a filter on leading keys lists only the matching folder of the origin tier.

    Methods:
    ----------
        list_files(partition: dict[str, str] | None = None) -> list[str]:
            Locations of the data files, optionally of the partitions that match the filter.
            The compact tier cannot prune files by partition, it lists every file of the snapshot.
        read(partition: dict[str, str] | None = None) -> pl.DataFrame:
            Rows of the data files with the partition columns added back as strings.
        read_file(location: str) -> pl.DataFrame:
            Rows of one data file with the partition columns of its location added back in front.
        read_snapshot() -> list[RunFile]:
            Files of the snapshot of the compact tier, empty when it has none.
        read_health(location: str) -> PartitionHealth | None:
            PartitionHealth of a data file, None when it has none.
        read_run(run_id: str) -> RunRecord | None:
            Record of a run, None when it has none.
        read_files(run_id: str) -> list[RunFile]:
            Files a run wrote, empty when the run has not finished.
        read_events(run_id: str) -> list[PartitionEvent]:
            Events of a run in the order they were recorded, empty when it has none.
        list_runs(days: list[str] | None = None) -> list[RunRecord]:
            Records of the runs that started on the days (`YYYY-MM-DD`), oldest first, default is the last 7 days.
        list_running(days: list[str] | None = None, owner: str | None = None) -> list[RunRecord]:
            The runs still running, optionally of one owner. The caller judges whether one has timed out.

    Raises:
    ----------
        ValueError: `read_snapshot` is called on the origin tier.

    """

    def __init__(
        self,
        storage: Storage,
        layout: AssetLayout,
        partitions: list[str] | None = None,
    ) -> None:
        self.storage = storage
        self.layout = layout
        self.partitions = list(partitions or [])

    def list_files(
        self,
        partition: dict[str, str] | None = None,
    ) -> list[str]:
        if self.layout.tier == Tier.COMPACT:
            return [_f.location for _f in self.read_snapshot()]

        _filter: dict[str, str] = {_k: str(_v) for _k, _v in (partition or {}).items()}

        # List only the folder the leading keys of the filter point at
        _leading: dict[str, str] = self._leading(_filter)
        _folder: str = self.layout.partition_path(_leading)

        # Keep the parquet files whose partitions match the whole filter
        _locations: list[str] = []
        for _o in self.storage.list_objects(_folder):
            if not _o.location.endswith(".parquet"):
                continue
            if not self._matches(_o.location, _filter):
                continue
            _locations.append(_o.location)
        return _locations

    def read(
        self,
        partition: dict[str, str] | None = None,
    ) -> pl.DataFrame:
        _frames: list[pl.DataFrame] = []
        for _location in self.list_files(partition):
            _frames.append(self.read_file(_location))
        if not _frames:
            return pl.DataFrame()

        _df: pl.DataFrame = pl.concat(_frames, how="diagonal_relaxed")
        if self.layout.tier != Tier.COMPACT or not partition:
            return _df

        # The compact files hold the partition columns,
        # so the filter is applied to the rows
        _filter: dict[str, str] = {}
        for _k, _v in partition.items():
            _filter[_k] = str(_v)
        if any(_k not in _df.columns for _k in _filter):
            return _df.clear()
        return _df.filter([pl.col(_k) == _v for _k, _v in _filter.items()])

    def read_file(
        self,
        location: str,
    ) -> pl.DataFrame:
        _bytes: bytes = io.BytesIO(self.storage.get(location))
        _df: pl.DataFrame = pl.read_parquet(_bytes)

        # An origin file does not hold the partition columns
        # add them back in front
        _parts: dict[str, str] = AssetLayoutParse.parse(location).partitions
        if _parts:
            _columns: list[pl.Expr] = []
            for _k, _v in _parts.items():
                _columns.append(pl.lit(_v).alias(_k))
            _df = _df.select(_columns + [pl.all()])
        return _df

    def read_snapshot(self) -> list[RunFile]:
        if self.layout.tier != Tier.COMPACT:
            _msg: str = "AssetRead: only the compact tier has a snapshot"
            raise ValueError(_msg)
        _rows: list[dict] = self._load(self.layout.snapshot_location()) or []
        return [RunFile.from_row(_r) for _r in _rows]

    def read_health(
        self,
        location: str,
    ) -> PartitionHealth | None:
        _loc: str = self.layout.health_location(location)
        _rows: list[dict] | None = self._load(_loc)
        if not _rows:
            return None
        return PartitionHealth.from_rows(_rows)

    def read_run(
        self,
        run_id: str,
    ) -> RunRecord | None:
        _loc: str = self.layout.run_location(run_id)
        _rows: list[dict] | None = self._load(_loc)
        if not _rows:
            return None
        return RunRecord.from_rows(_rows)

    def read_files(
        self,
        run_id: str,
    ) -> list[RunFile]:
        _loc: str = self.layout.files_location(run_id)
        _rows: list[dict] = self._load(_loc) or []
        return [RunFile.from_row(_r) for _r in _rows]

    def read_events(
        self,
        run_id: str,
    ) -> list[PartitionEvent]:
        _loc: str = self.layout.events_location(run_id)
        _rows: list[dict] = self._load(_loc) or []
        return [PartitionEvent.from_row(_r) for _r in _rows]

    def list_runs(
        self,
        days: list[str] | None = None,
    ) -> list[RunRecord]:
        _records: list[RunRecord] = []
        for _day in days or self._default_days():
            _run_path: str = self.layout.run_path(_day)
            for _o in self.storage.list_objects(_run_path):
                try:
                    _run_id: str = AssetLayoutParse.parse(_o.location).run_id
                except ValueError:
                    continue

                # Only the record, not the files and events objects beside it
                if self.layout.run_location(_run_id) != _o.location:
                    continue
                _rows: list[dict] = load_rows(self.storage.get(_o.location))
                _records.append(RunRecord.from_rows(_rows))
        return sorted(_records, key=lambda _r: _r.run_id)

    def list_running(
        self,
        days: list[str] | None = None,
        owner: str | None = None,
    ) -> list[RunRecord]:
        _results: list[RunRecord] = []
        for _r in self.list_runs(days):
            if _r.status != RunStatus.RUNNING:
                continue
            if owner is not None and _r.owner != owner:
                continue
            _results.append(_r)
        return _results

    # A run that died stays running, so look back a week
    @staticmethod
    def _default_days() -> list[str]:
        _now: datetime = datetime.now(timezone.utc)
        _res: list[str] = []
        for _n in range(_DEFAULT_DAYS - 1, -1, -1):
            _day: str = (_now - timedelta(days=_n)).strftime("%Y-%m-%d")
            _res.append(_day)
        return _res

    def _load(
        self,
        location: str,
    ) -> list[dict] | None:
        if not self.storage.exists(location):
            return None
        return load_rows(self.storage.get(location))

    # Leading declared keys the filter fixes, up to the first key it leaves out
    # e.g. keys [year, month, day] with filter {year, day} -> {year}, the folder year=... holds every match
    def _leading(
        self,
        filter_: dict[str, str],
    ) -> dict[str, str]:
        _leading: dict[str, str] = {}
        for _key in self.partitions:
            if _key not in filter_:
                break
            _leading[_key] = filter_[_key]
        return _leading

    @staticmethod
    def _matches(
        location: str,
        filter_: dict[str, str],
    ) -> bool:
        if not filter_:
            return True
        _parts: dict[str, str] = AssetLayoutParse.parse(location).partitions
        for _key, _value in filter_.items():
            if _parts.get(_key) != _value:
                return False
        return True
