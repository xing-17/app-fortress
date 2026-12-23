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
    at any point without losing data. The compact tier is not meant to be the latest, it holds what origin had
    when its files were made.

    A run only packs what changed. Every compact file of the snapshot lists the origin files it was made of
    (`sources`), so a run finds the origin files that are new and the ones that are gone (an overwrite deleted
    them). A compact file that lost a source, and a file whose sources add up to less than the target (the
    unfinished last group of an earlier run), are made again with the new origin files from the sources that are
    left. Every other file is kept as it is, neither read nor written. A snapshot without `sources`, or `full`,
    packs every origin file.

    The origin files to pack are ordered by location (partition values, then run id) and cut into groups whenever
    the running size reaches the target. Each group becomes one file `compact/partitions/<run_id>-<seq>.parquet`
    with a health beside it. The partition columns are written as real string columns in front, and the `_frts_`
    columns stay, so a row reads the same as it does from origin. Memory holds one group.

    The files only count once the run puts `compact/snapshot.json`, the list of its files: that single atomic
    put is the commit and the switch from the previous snapshot. A reader goes through the snapshot and never
    lists the folder, because files of an unfinished run sit there too. A run that finds the snapshot changed
    since it started, or the snapshot of a newer run, drops its own files instead of replacing it. After the
    commit the files the snapshot replaced are deleted at once, and the leftovers of other runs only after `grace`,
    so a run in progress is not raced.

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
        compact(run: Run | None = None, grace: timedelta = timedelta(hours=1), full: bool = False) -> list[RunFile]:
            Write the compact files and the snapshot and return the files of the snapshot, the previous ones when
            nothing changed. An origin without data writes nothing, and a run that was superseded returns an
            empty list. `full` packs every origin file again.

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
        self._prefix: str = f"{layout.kind_path(Kind.PARTITIONS)}/"

    def compact(
        self,
        run: Run | None = None,
        grace: timedelta = timedelta(hours=1),
        full: bool = False,
    ) -> list[RunFile]:
        _run: Run = run or Run.new()
        _previous: list[RunFile] = self._compacted.read_snapshot()
        _origin: dict[str, ObjectInfo] = self._list_origin()
        if not _origin:
            return []

        _plan: tuple[list[RunFile], list[str]] | None = self._plan(_previous, _origin, full)
        if _plan is None:
            return _previous
        _kept, _pool = _plan

        _groups: list[list[ObjectInfo]] = self._group([_origin[_s] for _s in self._ordered(_pool)])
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

        if self._superseded(_run, _previous):
            self._discard(_run)
            return []

        # The commit, a reader sees the whole new snapshot or the previous one
        _snapshot: list[RunFile] = _kept + _files
        self.storage.put(
            location=self._compact_layout.snapshot_location(),
            data=dump_rows([_f.to_row() for _f in _snapshot]),
        )
        self._remove_stale(_run, grace, _previous, _snapshot)
        return _snapshot

    # The origin data files by their path under the partitions folder, the form `sources` keeps
    def _list_origin(self) -> dict[str, ObjectInfo]:
        _found: dict[str, ObjectInfo] = {}
        for _o in self.storage.list_objects(self._prefix):
            if not _o.location.endswith(".parquet"):
                continue
            try:
                AssetLayoutParse.parse(_o.location)
            except ValueError:
                continue
            _found[_o.location[len(self._prefix) :]] = _o
        return _found

    # What stays and what is packed (sources), None when nothing would change
    def _plan(
        self,
        previous: list[RunFile],
        origin: dict[str, ObjectInfo],
        full: bool,
    ) -> tuple[list[RunFile], list[str]] | None:
        if full or any(not _f.sources for _f in previous):
            return [], list(origin)

        _covered: set[str] = set()
        _kept: list[RunFile] = []
        _redo: list[str] = []
        _lost: bool = False
        _unsealed: int = 0
        for _f in previous:
            _covered.update(_f.sources)
            _left: list[str] = [_s for _s in _f.sources if _s in origin]
            _gone: bool = len(_left) < len(_f.sources)
            if not _gone and sum(origin[_s].bytes for _s in _left) >= self.target_bytes:
                _kept.append(_f)
                continue
            _redo.extend(_left)
            _lost = _lost or _gone
            _unsealed += 0 if _gone else 1

        _new: list[str] = [_s for _s in origin if _s not in _covered]
        if not _new and not _lost and _unsealed < 2:
            return None
        return _kept, _redo + _new

    # The order the files are packed: partition values, then run id
    def _ordered(
        self,
        sources: list[str],
    ) -> list[str]:
        def _key(_source: str) -> tuple[tuple[str, ...], str]:
            _parsed = AssetLayoutParse.parse(self._prefix + _source)
            return tuple(_parsed.partitions.values()), _parsed.run_id

        return sorted(sources, key=_key)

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
            sources=tuple(_l[len(self._prefix) :] for _l in locations),
        )

    # The snapshot is not the one this run started from, or a newer run already switched,
    # replacing it would drop files of the other run or make the compact tier older
    def _superseded(
        self,
        run: Run,
        started: list[RunFile],
    ) -> bool:
        _snapshot: list[RunFile] = self._compacted.read_snapshot()
        if {_f.location for _f in _snapshot} != {_f.location for _f in started}:
            return True
        return bool(_snapshot) and max(_f.run_id for _f in _snapshot) > run.run_id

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

    # The files the new snapshot replaced go at once,
    # the leftovers of older runs once they are older than the grace period,
    # data before health
    def _remove_stale(
        self,
        run: Run,
        grace: timedelta,
        previous: list[RunFile],
        snapshot: list[RunFile],
    ) -> None:
        _health = self._compact_layout.health_location
        _live: set[str] = set()
        for _f in snapshot:
            _live.update((_f.location, _health(_f.location)))
        _replaced: set[str] = set()
        for _f in previous:
            _replaced.update((_f.location, _health(_f.location)))
        _replaced -= _live

        _cutoff: datetime = datetime.now(timezone.utc) - grace
        for _kind in (Kind.PARTITIONS, Kind.HEALTH):
            for _o in self.storage.list_objects(self._compact_layout.kind_path(_kind)):
                if _o.location in _live:
                    continue
                if _o.location in _replaced:
                    self.storage.delete(_o.location)
                    continue
                try:
                    _parsed = AssetLayoutParse.parse(_o.location)
                except ValueError:
                    continue
                if _parsed.run_id >= run.run_id:
                    continue
                if Run(run_id=_parsed.run_id).run_datetime > _cutoff:
                    continue
                self.storage.delete(_o.location)
