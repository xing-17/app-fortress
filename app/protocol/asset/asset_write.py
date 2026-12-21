from __future__ import annotations

import hashlib
import io
from datetime import datetime, timedelta, timezone

import polars as pl

from app.protocol._common.protocol_json import dump_rows
from app.protocol.asset.asset_definition_history import AssetDefinitionHistory
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.asset.asset_read import AssetRead
from app.protocol.constant.constant import (
    COLUMN_RUN_DATETIME,
    COLUMN_RUN_ID,
    RESERVED_PREFIX,
    EventLevel,
    Kind,
    WriteMode,
)
from app.protocol.metadata.asset_definition import AssetDefinition
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.protocol.metadata.column_definition import ColumnDefinition
from app.protocol.metadata.column_quality import ColumnQuality
from app.protocol.metadata.partition_event import PartitionEvent
from app.protocol.metadata.partition_health import PartitionHealth
from app.protocol.run.run import Run
from app.protocol.run.run_file import RunFile
from app.protocol.run.run_record import RunRecord
from app.protocol.run.run_status import RunStatus
from app.protocol.storage.storage import Storage

_RUN_DATETIME = pl.Datetime("us", "UTC")


class AssetWrite:
    """
    Commits the data of one dataset to the origin tier and keeps the records of its runs.

    A run is `start_run`, one `write`, then `finish_run`, or `fail_run` when anything fails. Only the final
    state counts: a run id that is started again overwrites what its earlier attempt left, the files by name,
    the record and the failure it held included.

    The df is split by the partition keys, one file per partition named `<run_id>.parquet`. The partition columns
    are dropped from the file because the location carries them, and the reserved `_frts_run_datetime` and
    `_frts_run_id` columns are added to every file. A run writes one file per partition, so a partition is written
    once per run: `write` may be called again for other partitions, and `finish_run` takes the health of every call.

    A write first writes the definition when it changed, then per partition: health, then data, then in overwrite
    mode the deletion of the data files of older runs in that partition with their health. The data file is the
    commit, so a health without data is an orphan that readers ignore and `clean` removes. A failed write is not
    rolled back, and an overwrite deletes only after its own file exists, so the old data is still there on failure.
    An overwrite never deletes a file of the same or a newer run, so concurrent overwrites never empty a partition.

    Args:
    ----------
        storage (Storage):
            Where the vault is.
        layout (AssetLayout):
            AssetLayout of the dataset, its tier must be origin.
        partitions (list[str]):
            Partition keys of the dataset in location order, default is [].
        description (str):
            What the dataset is, written to the definition, default is "".
        frequency (str):
            Update frequency, written to the definition, default is "".
        column_annotations (list[ColumnAnnotation]):
            Descriptions and units of the columns, written to the definition, default is [].

    Methods:
    ----------
        start_run(run: Run, owner: str, mode: WriteMode, events: list[PartitionEvent] | None = None) -> RunRecord:
            Record the run as running and drop the files and events an earlier attempt left. Optional first events.
        write(df: pl.DataFrame, run: Run, mode: WriteMode = WriteMode.APPEND) -> list[PartitionHealth]:
            Commit the df, return the health of every file written, an empty df writes nothing.
        finish_run(run: Run, healths: list[PartitionHealth], events: list[PartitionEvent] | None = None) -> RunRecord:
            Write the files of the run and its events, the automatic ones from the health and the given ones
            after those of `start_run`, then record success.
        fail_run(run: Run, error: str, events: list[PartitionEvent] | None = None) -> RunRecord:
            Record the failure with its error and add the given events.
        clean(partitions: list[dict[str, str]] | None = None, grace: timedelta = timedelta(hours=1)) -> None:
            Delete the health that has no data file and whose run started more than `grace` ago, so a run in
            progress is not raced. A dataset calls it after each run with the partitions the run wrote;
            None scans the whole dataset and is for manual operation only.
        fail_interrupted(owner: str, days: list[str] | None = None) -> list[RunRecord]:
            Fail the runs of the owner that are still running, for a node restart that knows they are dead.
            Days are `YYYY-MM-DD`, default is the last 7 days. Files they left are not touched.
        build_health(location: str, group: pl.DataFrame, data: bytes, run: Run, definition_hash: str) -> PartitionHealth:
            Health of a file whose business columns are `group` and whose bytes are `data`, shared with `AssetCompact`.

    Raises:
    ----------
        ValueError: The df lacks a partition column, has a reserved column, has no data column, has a null
            partition value, or a partition value cannot be a location segment. Nothing is written in these cases.
            Also raised when a run is finished or failed without being started, or failed without an error.

    """

    def __init__(
        self,
        storage: Storage,
        layout: AssetLayout,
        partitions: list[str] | None = None,
        *,
        description: str = "",
        frequency: str = "",
        column_annotations: list[ColumnAnnotation] | None = None,
    ) -> None:
        self.storage = storage
        self.layout = layout
        self.partitions = list(partitions or [])
        self.description = description
        self.frequency = frequency
        self.column_annotations = list(column_annotations or [])
        self._reader = AssetRead(
            storage=storage,
            layout=layout,
            partitions=self.partitions,
        )
        self._history = AssetDefinitionHistory(
            storage=storage,
            layout=layout,
        )

    def start_run(
        self,
        run: Run,
        owner: str,
        mode: WriteMode,
        events: list[PartitionEvent] | None = None,
    ) -> RunRecord:
        _record: RunRecord = RunRecord(
            run_id=run.run_id,
            owner=owner,
            status=RunStatus.RUNNING,
            mode=WriteMode(mode),
            started_at=self._now(),
        )
        self._put_rows(
            location=self.layout.run_location(run.run_id),
            rows=_record.to_rows(),
        )

        # An earlier attempt of the same run must not leave a file list or events behind
        self.storage.delete(self.layout.files_location(run.run_id))
        self.storage.delete(self.layout.events_location(run.run_id))
        self._add_events(run, list(events or []))
        return _record

    def write(
        self,
        df: pl.DataFrame,
        run: Run,
        mode: WriteMode = WriteMode.APPEND,
    ) -> list[PartitionHealth]:
        _mode: WriteMode = WriteMode(mode)
        # An empty fetch has no columns at all, so it must not be held to the partition columns
        if df.height == 0:
            return []
        self._check_df(df)

        # Resolve every location first so a bad partition value fails
        # before any file is written
        _units: list[tuple[str, dict[str, str], pl.DataFrame]] = []
        for _parts, _group in self._split(df):
            _location: str = self.layout.data_location(
                partitions=_parts,
                run_id=run.run_id,
            )
            _units.append((_location, _parts, _group))
        _units.sort(key=lambda _u: _u[0])

        _definition: AssetDefinition = self._definition(df, run)
        self._commit_definition(_definition)

        _healths: list[PartitionHealth] = []
        for _location, _parts, _group in _units:
            _health: PartitionHealth = self._commit(
                location=_location,
                partitions=_parts,
                group=_group,
                run=run,
                mode=_mode,
                definition=_definition,
            )
            _healths.append(_health)
        return _healths

    def finish_run(
        self,
        run: Run,
        healths: list[PartitionHealth],
        events: list[PartitionEvent] | None = None,
    ) -> RunRecord:
        _record: RunRecord = self._started(run)

        # One entry per data file the run wrote
        _files: list[RunFile] = []
        for _h in healths:
            _files.append(
                RunFile(
                    run_id=run.run_id,
                    location=_h.location,
                    partition=AssetLayoutParse.parse(_h.location).partition,
                    rows=_h.rows,
                    bytes=_h.bytes,
                )
            )
        self._put_rows(
            location=self.layout.files_location(run.run_id),
            rows=[_f.to_row() for _f in _files],
        )

        # Events from the health come first, then the ones the caller gave
        _all_events: list[PartitionEvent] = self._health_events(healths) + list(events or [])
        self._add_events(run, _all_events)

        _done: RunRecord = _record.clone(
            status=RunStatus.SUCCESS,
            finished_at=self._now(),
            error="",
            file_count=len(_files),
            row_count=sum(_f.rows for _f in _files),
        )
        self._put_rows(
            location=self.layout.run_location(run.run_id),
            rows=_done.to_rows(),
        )
        return _done

    def fail_run(
        self,
        run: Run,
        error: str,
        events: list[PartitionEvent] | None = None,
    ) -> RunRecord:
        _record: RunRecord = self._started(run)
        _failed: RunRecord = _record.clone(
            status=RunStatus.FAILED,
            finished_at=self._now(),
            error=error,
        )
        self._add_events(run, list(events or []))
        self._put_rows(
            location=self.layout.run_location(run.run_id),
            rows=_failed.to_rows(),
        )
        return _failed

    def clean(
        self,
        partitions: list[dict[str, str]] | None = None,
        grace: timedelta = timedelta(hours=1),
    ) -> None:
        _cutoff: datetime = self._now() - grace

        # None means the whole dataset, an empty partition addresses the folder root
        _scopes: list[dict[str, str]] = [{}]
        if partitions is not None:
            _scopes = [{_k: str(_v) for _k, _v in _p.items()} for _p in partitions]

        for _scope in _scopes:
            _data_folder: str = self.layout.partition_path(_scope)
            _health_folder: str = self.layout.partition_path(_scope, Kind.HEALTH)
            _data_locations: set[str] = {_o.location for _o in self.storage.list_objects(_data_folder)}

            for _o in self.storage.list_objects(_health_folder):
                try:
                    _parsed = AssetLayoutParse.parse(_o.location)
                except ValueError:
                    continue

                # A run inside the grace period may still be writing its data file
                if Run(run_id=_parsed.run_id).run_datetime > _cutoff:
                    continue

                _data_location: str = self.layout.data_location(_parsed.partitions, _parsed.run_id)
                if _data_location not in _data_locations:
                    self.storage.delete(_o.location)

    def fail_interrupted(
        self,
        owner: str,
        days: list[str] | None = None,
    ) -> list[RunRecord]:
        _failed_records: list[RunRecord] = []
        for _record in self._reader.list_running(days, owner):
            _failed: RunRecord = _record.clone(
                status=RunStatus.FAILED,
                finished_at=self._now(),
                error="interrupted",
            )
            self._put_rows(
                location=self.layout.run_location(_record.run_id),
                rows=_failed.to_rows(),
            )
            _failed_records.append(_failed)
        return _failed_records

    # Nothing is written when any of these checks fails
    def _check_df(
        self,
        df: pl.DataFrame,
    ) -> None:
        _missing: list[str] = [_k for _k in self.partitions if _k not in df.columns]
        if _missing:
            _msg: str = f"AssetWrite: df lacks partition columns {_missing}"
            raise ValueError(_msg)

        _reserved: list[str] = [_c for _c in df.columns if _c.startswith(RESERVED_PREFIX)]
        if _reserved:
            _msg: str = f"AssetWrite: df has reserved columns {_reserved}"
            raise ValueError(_msg)

        _data_columns: list[str] = [_c for _c in df.columns if _c not in self.partitions]
        if not _data_columns:
            _msg: str = "AssetWrite: df has no data column"
            raise ValueError(_msg)

    # One (partition values, rows without the partition columns) per partition
    def _split(
        self,
        df: pl.DataFrame,
    ) -> list[tuple[dict[str, str], pl.DataFrame]]:
        if not self.partitions:
            return [({}, df)]

        _groups = df.partition_by(
            by=self.partitions,
            as_dict=True,
            maintain_order=True,
        )
        _res: list[tuple[dict[str, str], pl.DataFrame]] = []
        for _key, _group in _groups.items():
            if any(_v is None for _v in _key):
                _msg: str = f"AssetWrite: partition key {_key} contains null value"
                raise ValueError(_msg)
            _values: list[str] = [str(_v) for _v in _key]
            _res.append((dict(zip(self.partitions, _values)), _group.drop(self.partitions)))
        return _res

    def _definition(
        self,
        df: pl.DataFrame,
        run: Run,
    ) -> AssetDefinition:
        _annotations: dict[str, ColumnAnnotation] = {}
        for _a in self.column_annotations:
            _annotations[_a.name] = _a

        # Partition columns come first and are strings, because their values come from the location
        _typed: list[tuple[str, str]] = [(_k, str(pl.String)) for _k in self.partitions]
        for _name, _dtype in df.schema.items():
            if _name not in self.partitions:
                _typed.append((_name, str(_dtype)))

        _columns: list[ColumnDefinition] = []
        for _name, _dtype in _typed:
            _annotation: ColumnAnnotation = _annotations.get(_name) or ColumnAnnotation(name=_name)
            _columns.append(
                ColumnDefinition(
                    name=_name,
                    dtype=_dtype,
                    description=_annotation.description,
                    unit=_annotation.unit,
                )
            )
        return AssetDefinition(
            source=self.layout.source,
            dataset=self.layout.dataset,
            run_id=run.run_id,
            columns=_columns,
            description=self.description,
            frequency=self.frequency,
            partitions=self.partitions,
        )

    def _commit_definition(
        self,
        definition: AssetDefinition,
    ) -> None:
        if self._history.is_current(definition):
            return
        _location = self.layout.definition_location(
            run_id=definition.run_id,
            hash8=definition.hash8,
        )
        self.storage.put(
            location=_location,
            data=dump_rows(definition.to_rows()),
        )
        # A run started again with another schema leaves its earlier version behind, the last attempt wins
        for _run_id, _hash8 in self._history.versions():
            if _run_id == definition.run_id and _hash8 != definition.hash8:
                self.storage.delete(self.layout.definition_location(_run_id, _hash8))

    def _commit(
        self,
        location: str,
        partitions: dict[str, str],
        group: pl.DataFrame,
        run: Run,
        mode: WriteMode,
        definition: AssetDefinition,
    ) -> PartitionHealth:
        _buffer = io.BytesIO()
        self._stamp(group, run).write_parquet(_buffer)

        _data: bytes = _buffer.getvalue()
        _health: PartitionHealth = self.build_health(
            location=location,
            group=group,
            data=_data,
            run=run,
            definition_hash=definition.definition_hash,
        )

        # Health first and data last, the data file is the commit
        self._put_rows(
            location=self.layout.health_location(location),
            rows=_health.to_rows(),
        )
        self.storage.put(location, _data)
        if mode == WriteMode.OVERWRITE:
            self._delete_older(partitions, run)
        return _health

    # Counts cover the business columns only,
    # `group` has no partition and no reserved column
    @staticmethod
    def build_health(
        location: str,
        group: pl.DataFrame,
        data: bytes,
        run: Run,
        definition_hash: str,
    ) -> PartitionHealth:
        _complete_rows: int = int(group.select(pl.all_horizontal(pl.all().is_not_null()).sum()).item())
        _duplicate_rows: int = AssetWrite._count_duplicate_rows(group)

        _columns: list[ColumnQuality] = []
        for _c in group.columns:
            _columns.append(
                ColumnQuality(
                    name=_c,
                    dtype=str(group.schema[_c]),
                    null_count=group[_c].null_count(),
                    unique_count=group[_c].n_unique(),
                )
            )
        return PartitionHealth(
            location=location,
            run_id=run.run_id,
            rows=group.height,
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            definition_hash=definition_hash,
            complete_rows=_complete_rows,
            duplicate_rows=_duplicate_rows,
            columns=_columns,
        )

    # Rows that have a twin; `is_duplicated` on millions of rows takes gigabytes,
    # so only the rows whose row hash repeats are compared in full
    @staticmethod
    def _count_duplicate_rows(group: pl.DataFrame) -> int:
        if group.height < 2:
            return 0
        _hashes: pl.Series = group.hash_rows()
        _sorted: pl.Series = _hashes.sort()
        _same: pl.Series = _sorted.slice(1) == _sorted.slice(0, _sorted.len() - 1)
        if not _same.any():
            return 0
        _repeated: pl.Series = _sorted.slice(1).filter(_same)
        return int(group.filter(_hashes.is_in(_repeated.implode())).is_duplicated().sum())

    # Only the files directly in the partition folder, and never one of the same or a newer run
    def _delete_older(
        self,
        partitions: dict[str, str],
        run: Run,
    ) -> None:
        _folder: str = self.layout.partition_path(partitions)
        for _o in self.storage.list_objects(_folder):
            # list_objects is recursive,
            # skip the files of deeper partition folders
            _parent: str = _o.location.rsplit("/", 1)[0]
            if _parent != _folder:
                continue
            try:
                _parsed = AssetLayoutParse.parse(_o.location)
            except ValueError:
                continue
            if _parsed.run_id < run.run_id:
                self.storage.delete(_o.location)
                self.storage.delete(self.layout.health_location(_o.location))

    @staticmethod
    def _stamp(
        df: pl.DataFrame,
        run: Run,
    ) -> pl.DataFrame:
        return df.with_columns(
            pl.lit(run.run_datetime, dtype=_RUN_DATETIME).alias(COLUMN_RUN_DATETIME),
            pl.lit(run.run_id, dtype=pl.String).alias(COLUMN_RUN_ID),
        )

    @staticmethod
    def _health_events(healths: list[PartitionHealth]) -> list[PartitionEvent]:
        _res: list[PartitionEvent] = []
        for _h in healths:
            _partition = AssetLayoutParse.parse(_h.location).partition
            _empty = [_c.name for _c in _h.columns if _c.null_count == _h.rows]
            if _empty:
                _res.append(
                    PartitionEvent(
                        level=EventLevel.WARNING,
                        code="all_null_columns",
                        message=f"Columns are entirely null: {', '.join(_empty)}",
                        partition=_partition,
                    )
                )
            if _h.duplicate_rows:
                _res.append(
                    PartitionEvent(
                        level=EventLevel.WARNING,
                        code="duplicate_rows",
                        message=f"{_h.duplicate_rows} of {_h.rows} rows are duplicated",
                        partition=_partition,
                    )
                )
        return _res

    def _started(
        self,
        run: Run,
    ) -> RunRecord:
        _record: RunRecord | None = self._reader.read_run(run.run_id)
        if _record is None:
            _msg: str = f"AssetWrite: run {run.run_id} was not started"
            raise ValueError(_msg)
        return _record

    # The events object is replaced whole, so the events already there are read and kept
    def _add_events(
        self,
        run: Run,
        events: list[PartitionEvent],
    ) -> None:
        if not events:
            return
        _all = self._reader.read_events(run.run_id) + events
        self._put_rows(
            location=self.layout.events_location(run.run_id),
            rows=[_e.to_row(run.run_id) for _e in _all],
        )

    def _put_rows(self, location: str, rows: list[dict]) -> None:
        self.storage.put(location, dump_rows(rows))

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
