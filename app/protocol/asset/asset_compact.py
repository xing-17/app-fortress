from __future__ import annotations

import io
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import polars as pl

from app.protocol._common.protocol_json import dump_rows
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.asset.asset_read import AssetRead
from app.protocol.asset.asset_write import AssetWrite
from app.protocol.constant.constant import RESERVED_PREFIX, Kind, Tier
from app.protocol.metadata.partition_health import PartitionHealth
from app.protocol.run.run import Run
from app.protocol.run.run_file import RunFile
from app.protocol.storage.object_info import ObjectInfo
from app.protocol.storage.storage import Storage

DEFAULT_TARGET_BYTES: int = 128 * 1024 * 1024


class AssetCompact:
    """
    Rebuilds the compact tier of one dataset from its origin tier, for reading efficiency only.

    Many small origin files become a few big ones with the same rows. Nothing is deduplicated, no write mode is
    looked at and the origin tier is only read, never changed, so a compact run can be repeated or abandoned
    at any point without losing data.

    The origin files are ordered by (partition values, run id) and cut into groups whenever the running size
    reaches the target, so the groups cover consecutive ranges of the partition keys. Each group becomes one file
    `compact/partitions/<run_id>-<seq>.parquet` with a health beside it. The partition columns are written as
    real string columns in front, and the `_frts_` columns stay, so a row reads the same as it does from origin.
    One origin file holds one partition of one run, so the concatenation of the files is already ordered by
    (partition keys, `_frts_run_datetime`, `_frts_run_id`) and nothing is sorted. Memory holds one group.

    The files only count once the run puts `compact/snapshot.json`, the list of its files: that single atomic
    put is the commit and the switch from the previous compact run. A reader goes through the snapshot and never
    lists the folder, because files of an unfinished run sit there too. A run that finds a snapshot of a
    newer run drops its own files instead of replacing it. The files of older runs are deleted only after
    `grace`, so a reader of the previous snapshot is not cut off and a run in progress is not raced.

    Args:
    ----------
        storage (Storage):
            Where the vault is.
        layout (AssetLayout):
            AssetLayout of the dataset, its tier must be origin.
        target_bytes (int):
            Size of the origin files, as stored, that makes a group, default is 128 MiB.

    Methods:
    ----------
        compact(run: Run | None = None, grace: timedelta = timedelta(hours=1)) -> list[RunFile]:
            Write the compact files and their snapshot and return the files of the snapshot. An origin without
            data writes nothing, and a run that was superseded returns an empty list.

    Raises:
    ----------
        ValueError: The layout is not origin or the target is not positive.
        FileNotFoundError: An origin file was deleted while it was compacted, the run's own files are removed
            and the run can be repeated.

    """

    def __init__(
        self,
        storage: Storage,
        layout: AssetLayout,
        *,
        target_bytes: int = DEFAULT_TARGET_BYTES,
    ) -> None:
        if layout.tier != Tier.ORIGIN:
            _msg: str = "AssetCompact: the layout must be the origin tier"
            raise ValueError(_msg)
        if target_bytes <= 0:
            _msg: str = "AssetCompact: the target size must be positive"
            raise ValueError(_msg)
        self.storage = storage
        self.layout = layout
        self.target_bytes = target_bytes
        self._compact_layout: AssetLayout = replace(
            layout,
            tier=Tier.COMPACT,
        )
        self._origin = AssetRead(
            storage=storage,
            layout=layout,
        )
        self._compacted = AssetRead(
            storage=storage,
            layout=self._compact_layout,
        )

    def compact(
        self,
        run: Run | None = None,
        grace: timedelta = timedelta(hours=1),
    ) -> list[RunFile]:
        _run: Run = run or Run.new()
        _plan: list[ObjectInfo] = self._plan()
        _groups: list[list[ObjectInfo]] = self._group(_plan)
        if not _groups:
            return []

        _files: list[RunFile] = []
        try:
            for _seq, _group in enumerate(_groups):
                _run_file: RunFile = self._write_group(
                    run=_run,
                    seq=_seq,
                    locations=[_o.location for _o in _group],
                )
                _files.append(_run_file)
        except Exception:
            self._discard(_run)
            raise

        if self._superseded(_run):
            self._discard(_run)
            return []

        # The commit, a reader sees the whole new snapshot or the previous one
        self.storage.put(
            location=self._compact_layout.snapshot_location(),
            data=dump_rows([_f.to_row() for _f in _files]),
        )
        self._remove_stale(_run, grace)
        return _files

    # The origin data files in the order they are compacted
    def _plan(self) -> list[ObjectInfo]:
        _found: list[tuple[tuple[tuple[str, ...], str], ObjectInfo]] = []
        _path: str = self.layout.kind_path(Kind.PARTITIONS)
        for _o in self.storage.list_objects(_path):
            if not _o.location.endswith(".parquet"):
                continue
            try:
                _parsed = AssetLayoutParse.parse(_o.location)
            except ValueError:
                continue
            _found.append(((tuple(_parsed.partitions.values()), _parsed.run_id), _o))
        _found.sort(key=lambda _item: _item[0])
        return [_o for _, _o in _found]

    # A group is closed as soon as it reaches the target, the last one holds what is left
    def _group(
        self,
        objects: list[ObjectInfo],
    ) -> list[list[ObjectInfo]]:
        _groups: list[list[ObjectInfo]] = []
        _current: list[ObjectInfo] = []
        _size: int = 0
        for _o in objects:
            _current.append(_o)
            _size += _o.bytes
            if _size >= self.target_bytes:
                _groups.append(_current)
                _current, _size = [], 0
        if _current:
            _groups.append(_current)
        return _groups

    def _write_group(
        self,
        run: Run,
        seq: int,
        locations: list[str],
    ) -> RunFile:
        _keys: list[str] = []
        for _location in locations:
            for _key in AssetLayoutParse.parse(_location).partitions:
                if _key not in _keys:
                    _keys.append(_key)

        _frames: list[pl.DataFrame] = []
        for _location in locations:
            _frames.append(self._origin.read_file(_location))

        _df: pl.DataFrame = pl.concat(
            _frames,
            how="diagonal_relaxed",
        )
        del _frames

        _buffer = io.BytesIO()
        _df.write_parquet(_buffer)
        _data: bytes = _buffer.getvalue()

        # Health counts the business columns only
        # like the health of an origin file
        _business: list[str] = []
        for _c in _df.columns:
            if _c not in _keys and not _c.startswith(RESERVED_PREFIX):
                _business.append(_c)

        _location: str = self._compact_layout.compact_location(
            run_id=run.run_id,
            seq=seq,
        )
        _health: PartitionHealth = AssetWrite.build_health(
            location=_location,
            group=_df.select(_business),
            data=_data,
            run=run,
            definition_hash="",  # a compact file mixes the versions of the definition
        )
        self.storage.put(
            location=self._compact_layout.health_location(_location),
            data=dump_rows(_health.to_rows()),
        )
        self.storage.put(
            location=_location,
            data=_data,
        )
        return RunFile(
            run_id=run.run_id,
            location=_location,
            rows=_df.height,
            bytes=len(_data),
        )

    # A newer run already switched
    # replacing its snapshot would only make the compact tier older
    def _superseded(
        self,
        run: Run,
    ) -> bool:
        _snapshot: list[RunFile] = self._compacted.read_snapshot()
        return bool(_snapshot) and _snapshot[0].run_id > run.run_id

    # Only the files of this very run
    def _discard(
        self,
        run: Run,
    ) -> None:
        for _kind in (Kind.PARTITIONS, Kind.HEALTH):
            for _o in self.storage.list_objects(self._compact_layout.kind_path(_kind)):
                try:
                    _parsed = AssetLayoutParse.parse(_o.location)
                except ValueError:
                    continue
                if _parsed.run_id == run.run_id:
                    self.storage.delete(_o.location)

    # Files of older runs,
    # once they are older than the grace period,
    # data before health
    def _remove_stale(
        self,
        run: Run,
        grace: timedelta,
    ) -> None:
        _cutoff: datetime = datetime.now(timezone.utc) - grace
        for _kind in (Kind.PARTITIONS, Kind.HEALTH):
            for _o in self.storage.list_objects(self._compact_layout.kind_path(_kind)):
                try:
                    _parsed = AssetLayoutParse.parse(_o.location)
                except ValueError:
                    continue
                if _parsed.run_id >= run.run_id:
                    continue
                if Run(run_id=_parsed.run_id).run_datetime > _cutoff:
                    continue
                self.storage.delete(_o.location)
