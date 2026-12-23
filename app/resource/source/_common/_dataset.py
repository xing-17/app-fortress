from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, ClassVar

import polars as pl

from app.internal.abstract.domain import IAbstractDomain
from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.constant.sourceprovider import SourceProvider
from app.internal.logstream import LogStream
from app.protocol.asset.asset_compact import AssetCompact
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.asset.asset_read import AssetRead
from app.protocol.asset.asset_write import AssetWrite
from app.protocol.constant.constant import Tier, WriteMode
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.protocol.metadata.partition_health import PartitionHealth
from app.protocol.run.run import Run
from app.protocol.run.run_file import RunFile
from app.protocol.run.run_record import RunRecord
from app.protocol.storage.storage import Storage
from app.resource.source._common._run_events import RunEvents


@dataclass(kw_only=True)
class BaseDataset(
    IAbstractDomain,
    ABC,
):
    """
    Base class for datasets in the source system, constructed via `BaseSource.dataset()`

    The dataset declares what to pull (`fetch`) and how to shape it (`transform`), `run` is one run of the
    protocol: start it, fetch, transform and write, then finish it, or fail it when anything raises.
    The warnings and errors the dataset logs during the run become the events of the run.

    Args:
    ----------
        provider (SourceProvider):
            Source provider, declared by the subclass
        name (str):
            Dataset name, declared by the subclass
        partitions (list[str]):
            Partition keys of the dataset, default is []
        frequency (FrequencyOption):
            Update frequency, declared by the subclass
        description (str):
            Dataset description, default is ""
        write_mode (WriteMode):
            How a run treats the files already in a partition, declared by the subclass
        compact_target_mb (int):
            Size in MiB of the origin files that make one compact file, default is 128
        column_annotations (list[ColumnAnnotation]):
            Description and unit of columns by column name, default is []
            A column that is not declared reads as an empty ColumnAnnotation
        log_stream (LogStream):
            Log stream shared by the source
        storage (Storage | None):
            Where the vault of the source is, set by the source, a dataset without it cannot run
        source (str | None):
            Name of the source that owns the dataset, set by the source, it names the folder in the vault
        owner (str | None):
            Who runs the dataset, set by the source, the name `fail_interrupted` looks for in the run records

    Methods:
    ----------
        fetch(params: dict[str, Any] | None = None) -> pl.DataFrame:
            Fetch raw data from the provider.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Transform the fetched data.
        run(params: dict[str, Any] | None = None, run: Run | None = None) -> RunRecord:
            Run the dataset once and return the finished record, a failure is recorded and re-raised.
            Pass the `run` of an earlier attempt to redrive it. Only the partitions the run wrote are cleaned.
        fail_interrupted(days: list[str] | None = None) -> list[RunRecord]:
            Mark the records of this owner that are still running as failed (error `interrupted`), days
            default to the last 7. Call it only when no run of the owner can be alive, e.g. a node that
            has just started, never from a compute. Nothing calls it for you.
        asset_read(tier: Tier = Tier.ORIGIN) -> AssetRead:
            Reader of a tier of the dataset, origin by default.
        asset_write() -> AssetWrite:
            Writer of the origin tier of the dataset.
        asset_compact() -> AssetCompact:
            Compactor that packs the origin tier into the compact tier.
        compact(grace: timedelta = timedelta(hours=1), full: bool = False) -> list[RunFile]:
            Compact what changed in origin and return the files of the compact tier, `full` packs everything again.
            It only reads origin and can be repeated any time.
        get_column_annotation(name: str) -> ColumnAnnotation:
            Description and unit of a column, empty when the dataset does not declare it.
        list_column_annotations() -> list[ColumnAnnotation]:
            All declared column descriptions.
        export() -> dict[str, Any]:
            Export the dataset identity as a dictionary.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider]
    name: ClassVar[str]
    partitions: ClassVar[list[str]] = []
    frequency: ClassVar[FrequencyOption]
    description: ClassVar[str] = ""
    write_mode: ClassVar[WriteMode]
    compact_target_mb: ClassVar[int] = 128
    column_annotations: ClassVar[list[ColumnAnnotation]] = []

    # Enforced instance variables
    log_stream: LogStream
    storage: Storage | None = field(default=None, repr=False)
    source: str | None = None
    owner: str | None = None

    @abstractmethod
    def fetch(
        self,
        params: dict[str, Any] | None = None,
    ) -> pl.DataFrame: ...

    @abstractmethod
    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame: ...

    def run(
        self,
        params: dict[str, Any] | None = None,
        run: Run | None = None,
    ) -> RunRecord:
        _writer: AssetWrite = self.asset_write()
        _run: Run = run or Run.new()

        _started: float = time.perf_counter()
        _writer.start_run(_run, self.owner, self.write_mode)
        with RunEvents(self.log_stream) as _events:
            try:
                _healths: list[PartitionHealth] = self._execute(_writer, _run, params)
                _record: RunRecord = _writer.finish_run(_run, _healths, _events.events)
            except Exception as e:
                _writer.fail_run(_run, f"{type(e).__name__}: {e}", _events.events)
                self.log_stream.error(f"Dataset {self.name} run {_run.run_id} failed: {e}")
                raise

        _seconds: float = time.perf_counter() - _started
        self.log_stream.info(
            f"Dataset {self.name} run {_run.run_id} OK in {_seconds:.2f}s",
            metrics={"files": _record.file_count, "rows": _record.row_count},
        )
        self._clean(_writer, _healths)
        return _record

    def fail_interrupted(
        self,
        days: list[str] | None = None,
    ) -> list[RunRecord]:
        _failed: list[RunRecord] = self.asset_write().fail_interrupted(self.owner, days)
        if _failed:
            self.log_stream.warning(f"Dataset {self.name} failed {len(_failed)} interrupted runs of {self.owner}")
        return _failed

    def asset_read(
        self,
        tier: Tier = Tier.ORIGIN,
    ) -> AssetRead:
        return AssetRead(
            storage=self._storage(),
            layout=self._layout(tier),
            partitions=self.partitions,
        )

    def asset_write(self) -> AssetWrite:
        return AssetWrite(
            storage=self._storage(),
            layout=self._layout(),
            partitions=self.partitions,
            description=self.description,
            frequency=str(self.frequency),
            column_annotations=self.column_annotations,
        )

    def asset_compact(self) -> AssetCompact:
        return AssetCompact(
            storage=self._storage(),
            layout=self._layout(),
            target_bytes=self.compact_target_mb * 1024 * 1024,
        )

    def compact(
        self,
        grace: timedelta = timedelta(hours=1),
        full: bool = False,
    ) -> list[RunFile]:
        _started: float = time.perf_counter()
        try:
            _files: list[RunFile] = self.asset_compact().compact(grace=grace, full=full)
        except Exception as e:
            self.log_stream.error(f"Dataset {self.name} compact failed: {e}")
            raise

        _seconds: float = time.perf_counter() - _started
        self.log_stream.info(
            f"Dataset {self.name} compact OK in {_seconds:.2f}s",
            metrics={"files": len(_files), "rows": sum(_f.rows for _f in _files)},
        )
        return _files

    # The default run is one fetch, one transform and one write,
    # a dataset that has to write in several steps overrides it
    def _execute(
        self,
        writer: AssetWrite,
        run: Run,
        params: dict[str, Any] | None,
    ) -> list[PartitionHealth]:
        _df: pl.DataFrame = self.fetch(params)
        _df = self.transform(_df)
        return writer.write(_df, run, self.write_mode)

    def _storage(self) -> Storage:
        if self.storage is None or not self.source or not self.owner:
            _msg: str = (
                f"Dataset {self.name} needs a storage, a source and an owner, construct it via BaseSource.dataset()"
            )
            raise RuntimeError(_msg)
        return self.storage

    def _layout(
        self,
        tier: Tier = Tier.ORIGIN,
    ) -> AssetLayout:
        self._storage()
        return AssetLayout(
            source=self.source,
            dataset=self.name,
            tier=tier,
        )

    # The run is already recorded, a failed clean only leaves orphans for the next one
    def _clean(
        self,
        writer: AssetWrite,
        healths: list[PartitionHealth],
    ) -> None:
        _partitions: list[dict[str, str]] = [AssetLayoutParse.parse(_h.location).partitions for _h in healths]
        try:
            writer.clean(partitions=_partitions)
        except Exception as e:
            self.log_stream.warning(f"Dataset {self.name} clean failed: {e}")

    def get_column_annotation(
        self,
        name: str,
    ) -> ColumnAnnotation:
        for col_desc in self.column_annotations:
            if col_desc.name == name:
                return col_desc
        return ColumnAnnotation(name=name)

    def list_column_annotations(self) -> list[ColumnAnnotation]:
        return list(self.column_annotations)

    def export(self) -> dict[str, Any]:
        # The class variables carry the identity
        # the instance holds only the log stream
        return {
            "provider": str(self.provider),
            "name": self.name,
            "description": self.description,
            "frequency": str(self.frequency),
            "partitions": list(self.partitions),
        }
