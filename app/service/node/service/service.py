from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from app.internal.constant.servicekind import ServiceKind
from app.internal.logstream import LogStream
from app.protocol._common.protocol_json import load_rows, to_iso
from app.protocol.asset.asset_definition_history import AssetDefinitionHistory
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.asset.asset_read import AssetRead
from app.protocol.constant.constant import Kind
from app.protocol.metadata.asset_definition import AssetDefinition
from app.protocol.metadata.partition_event import PartitionEvent
from app.protocol.metadata.partition_health import PartitionHealth
from app.protocol.run.run import Run
from app.protocol.run.run_record import RunRecord
from app.protocol.run.run_status import RunStatus
from app.resource.source._common._dataset import BaseDataset
from app.resource.source._common._source import BaseSource
from app.resource.vault import Vault, run_days, write_manifest
from app.service._common._service import BaseService
from app.service._common.auth import Principal
from app.service.machine.service.service import MachineService
from app.service.node.dra import (
    DRADataResult,
    DRAError,
    DRALimits,
    DRAMount,
    DRAPool,
    DRARefreshError,
    DRASession,
)
from app.service.node.service.errors import (
    NodeBadRequestError,
    NodeBusyError,
    NodeDatasetNotFoundError,
    NodeRunNotFoundError,
    NodeSourceNotFoundError,
)
from app.service.node.service.mounts import dataset_mount
from app.setting.service import MachineServiceSetting, NodeServiceSetting

# A failure message may carry paths or URLs, only its head leaves the node
_MAX_RUN_ERROR_CHARS = 500


class NodeService(BaseService[NodeServiceSetting]):
    """
    Data node, answers what its vaults hold and runs queries over them

    Catalog methods are answered from the vaults alone (the declared sources and datasets, and the metadata
    files of the protocol) and never touch the DRA engine. Only `query` does, through one isolated
    `DRASession` per caller.

    A node serves one or more vaults and names a source once: two vaults that both hold a source of the same
    name are refused at construction. A dataset is addressed by `source` and `dataset`, and is `<source>.<dataset>`
    in SQL.

    Sessions are pooled by `DRAPool` up to `setting.dra.max_sessions`, see there for the eviction
    rules. When every session is busy a new caller gets `DRABusyError`.

    The node owns a `MachineService` (the state of the host machine over time): it starts and
    stops with the node. It also writes the manifest of every vault when it starts and then every
    `setting.manifest_interval_seconds`.

    Dataset runs are started in the background, `submit_dataset_run` returns the run record at once.
    A source runs at most `source.max_threads` datasets at a time, the node runs at most
    `setting.max_threads` sources at a time, and a dataset never runs twice at the same time.
    A submit over any of these limits is refused with `NodeBusyError`, nothing is queued.
    On start the node fails the runs of its own name that an earlier process left running (see `node`), on
    stop it waits for the runs in flight.

    Args:
    ----------
        setting (NodeServiceSetting):
            Node service setting
        vaults (Mapping[str, Vault]):
            The vaults the node serves by name, built with the node name as the owner of their sources
        machine (MachineService | None):
            Machine service the node reports from, defaults to one on the default machine setting
        node (str):
            Node name, the owner of the runs it starts. Keep it stable across restarts,
            it is how the node finds its own interrupted runs, default is "centre"
        system_log (LogStream | None):
            The system log (the root of every other log), read by `list_system_logs`, none when absent

    Methods:
    ----------
        list_sources() -> list[dict]:
            Sources with their dataset names
        get_source(source) -> dict:
            One source with its dataset names
        list_logs(source, limit=None) -> list[dict]:
            Log events of a source, newest first, capped at `limit` when given
        list_node_logs(limit=None) -> list[dict]:
            Log events of the node itself (start, stop, recovered runs, failures), newest first, capped at `limit` when given
        list_system_logs(limit=None) -> list[dict]:
            Log events of the system log, newest first, capped at `limit` when given, empty without a system log
        list_datasets(source=None) -> list[dict]:
            Datasets of one source or all
        get_dataset(source, dataset) -> dict:
            One dataset
        list_assetfiles(source, dataset, since=None, until=None) -> list[dict]:
            Data files of a dataset, `modified_at` is the epoch seconds of the run that wrote the file
        list_qualities(source, dataset, since=None, until=None) -> list[dict]:
            Each data file with its health shaped as a quality report, None when it has no health
        page_assetfiles(source, dataset, limit, offset=0) -> dict:
            One page of the data files, newest first, as `{"items": [...], "total": n}`
        page_qualities(source, dataset, limit, offset=0) -> dict:
            One page of `list_qualities`, newest first, only the files of the page have their health read
        list_definitions(source, dataset) -> list[dict]:
            The versions of the definition, oldest first, each with the partitions written under it
        list_runs(source, dataset, status=None, limit=None) -> list[dict]:
            Run records of a dataset, newest first, optionally of one status and capped at limit
        submit_dataset_run(source, dataset, params=None) -> dict:
            Start a run of a dataset in the background, returns its running record
        get_dataset_run(source, dataset, id) -> dict:
            Record of one run with its events, poll it until its status is success or failed
        refresh_manifests() -> list[str]:
            Write the manifest of every vault now, returns the vaults it wrote
        query(caller, sql) -> DRADataResult:
            Run one SELECT in the caller's DRA session, created on first use
        list_machine_snapshots(hours=None) -> list[dict]:
            Snapshots of the host machine (cpu, memory, disk, network), oldest first
        reset_sessions() -> None:
            Close all idle sessions and retire the busy ones, the next query builds a new one

    """

    kind = ServiceKind.NODE

    def __init__(
        self,
        setting: NodeServiceSetting,
        vaults: Mapping[str, Vault],
        machine: MachineService | None = None,
        node: str = "centre",
        system_log: LogStream | None = None,
    ) -> None:
        super().__init__(setting)
        self._system_log: LogStream | None = system_log
        if machine is None:
            machine = MachineService(MachineServiceSetting())
        self._machine: MachineService = machine
        self._node: str = node

        # Source name -> its vault and the source itself
        self._vaults: dict[str, Vault] = dict(vaults)
        self._sources: dict[str, tuple[Vault, BaseSource]] = {}
        for _vault in self._vaults.values():
            for _name, _source in _vault.sources.items():
                if _name in self._sources:
                    _other: str = self._sources[_name][0].name
                    _msg: str = (
                        f"Source '{_name}' is in vaults '{_other}' and '{_vault.name}', "
                        "a node names a source once, rename one of them"
                    )
                    raise ValueError(_msg)
                self._sources[_name] = (_vault, _source)

        # Runs in flight, as (source, dataset)
        # one pool per source, both guarded by the lock
        self._run_lock = threading.Lock()
        self._active: set[tuple[str, str]] = set()
        self._run_pools: dict[str, ThreadPoolExecutor] = {}

        # Manifest refresh, stopped by the event
        self._manifest_stop = threading.Event()
        self._manifest_thread: threading.Thread | None = None

        # DRA session pool for this node
        # used to query ALL datasets
        self._pool = DRAPool(
            factory=self._build_session,
            max_sessions=setting.dra.max_sessions,
            max_idle_seconds=setting.dra.max_session_idle_seconds,
            on_close=self._log_session_closed,
        )

    def _require_running(self) -> None:
        if not self.is_running:
            _msg: str = f"{self.kind} is not running, state is {self.state}"
            raise RuntimeError(_msg)

    def _start(self) -> None:
        self._recover_runs()
        self._machine.start()
        self.refresh_manifests()
        _interval: float = self.setting.manifest_interval_seconds
        if _interval > 0:
            self._manifest_stop.clear()
            self._manifest_thread = threading.Thread(
                target=self._refresh_manifests_every,
                args=(_interval,),
                name="manifest",
                daemon=True,
            )
            self._manifest_thread.start()

    def _stop(self) -> None:
        self._manifest_stop.set()
        try:
            # Runs in flight are waited for
            # a new submit is refused since the node is not running
            self._wait_runs()
        finally:
            try:
                self.reset_sessions()
            finally:
                try:
                    if self._manifest_thread is not None:
                        self._manifest_thread.join()
                        self._manifest_thread = None
                finally:
                    self._machine.stop()

    def health(self) -> dict:
        _res: dict = super().health()
        _stats: dict = self._pool.stats()
        _res.update(_stats)
        return _res

    def _resolve_source(
        self,
        source: str,
    ) -> tuple[Vault, BaseSource]:
        _found: tuple[Vault, BaseSource] | None = self._sources.get(source)
        if _found is None:
            _msg: str = f"Source '{source}' not found on this node"
            raise NodeSourceNotFoundError(_msg)
        return _found

    def _resolve_dataset(
        self,
        source: BaseSource,
        dataset: str,
    ) -> BaseDataset:
        if dataset not in source.list_dataset_names():
            _msg: str = f"Dataset '{source.name}.{dataset}' not found on this node"
            raise NodeDatasetNotFoundError(_msg)
        return source.dataset(dataset)

    def _resolve(
        self,
        source: str,
        dataset: str,
    ) -> tuple[Vault, BaseDataset]:
        _vault, _source = self._resolve_source(source)
        return _vault, self._resolve_dataset(_source, dataset)

    # --------------------------------------------------
    # Catalog
    # --------------------------------------------------

    # Source Info
    def _retrieve_source_info(
        self,
        vault: Vault,
        source: BaseSource,
    ) -> dict[str, Any]:
        return {
            "name": source.name,
            "vault": vault.name,
            "provider": str(source.provider),
            "type": str(source.type),
            "board": str(source.board),
            "country": str(source.country),
            "description": source.description,
            "datasets": source.list_dataset_names(),
        }

    def list_sources(self) -> list[dict[str, Any]]:
        self._require_running()
        return [self._retrieve_source_info(_v, _s) for _v, _s in self._sources.values()]

    def get_source(
        self,
        source: str,
    ) -> dict[str, Any]:
        self._require_running()
        _vault, _source = self._resolve_source(source)
        return self._retrieve_source_info(_vault, _source)

    def list_logs(
        self,
        source: str,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        self._require_running()
        # `not > 0` also rejects NaN
        if limit is not None and not limit > 0:
            raise NodeBadRequestError("'limit' must be greater than 0")
        _, _source = self._resolve_source(source)
        return _source.list_logs(limit=limit)

    def list_node_logs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        # `not > 0` also rejects NaN
        if limit is not None and not limit > 0:
            raise NodeBadRequestError("'limit' must be greater than 0")
        return list(self.log.read(limit=limit))

    def list_system_logs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        # `not > 0` also rejects NaN
        if limit is not None and not limit > 0:
            raise NodeBadRequestError("'limit' must be greater than 0")
        if self._system_log is None:
            return []
        return list(self._system_log.read(limit=limit))

    # Dataset Info
    def _retrieve_dataset_info(
        self,
        vault: Vault,
        source: str,
        dataset: BaseDataset,
    ) -> dict[str, Any]:
        return {
            "vault": vault.name,
            "source": source,
            "dataset": f"{source}.{dataset.name}",
            "name": dataset.name,
            "provider": str(dataset.provider),
            "partitions": list(dataset.partitions),
            "write_mode": str(dataset.write_mode),
            "frequency": str(dataset.frequency),
            "description": dataset.description,
        }

    def list_datasets(
        self,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_running()
        if source is None:
            _items: list[tuple[Vault, BaseSource]] = list(self._sources.values())
        else:
            _items = [self._resolve_source(source)]

        _res: list[dict[str, Any]] = []
        for _vault, _source in _items:
            for _dataset in _source.list_datasets():
                _res.append(self._retrieve_dataset_info(_vault, _source.name, _dataset))
        return _res

    def get_dataset(
        self,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        self._require_running()
        _vault, _source = self._resolve_source(source)
        _dataset: BaseDataset = self._resolve_dataset(_source, dataset)
        return self._retrieve_dataset_info(_vault, _source.name, _dataset)

    # Data files

    @staticmethod
    def _epoch(value: datetime | float | None) -> float | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.timestamp()
        return float(value)

    def _list_files(
        self,
        dataset: BaseDataset,
        since: datetime | float | None,
        until: datetime | float | None,
    ) -> list[dict[str, Any]]:
        # The file name carries the run that wrote it, so the window needs no read of the file
        _since: float | None = self._epoch(since)
        _until: float | None = self._epoch(until)
        _layout: AssetLayout = AssetLayout(source=dataset.source, dataset=dataset.name)
        _res: list[dict[str, Any]] = []
        for _o in dataset.storage.list_objects(_layout.kind_path(Kind.PARTITIONS)):
            if not _o.location.endswith(".parquet"):
                continue
            _parsed = AssetLayoutParse.parse(_o.location)
            _stamp: float = Run(run_id=_parsed.run_id).run_datetime.timestamp()
            if _since is not None and _stamp < _since:
                continue
            if _until is not None and _stamp > _until:
                continue
            _res.append(
                {
                    "name": _o.location.rsplit("/", 1)[-1],
                    "location": _o.location,
                    "run_id": _parsed.run_id,
                    "partitions": dict(_parsed.partitions),
                    "size": _o.bytes,
                    "modified_at": _stamp,
                }
            )
        return _res

    def list_assetfiles(
        self,
        source: str,
        dataset: str,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
    ) -> list[dict[str, Any]]:
        self._require_running()
        _, _dataset = self._resolve(source, dataset)
        return self._list_files(_dataset, since, until)

    @staticmethod
    def _page_of(
        files: list[dict[str, Any]],
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]:
        if limit < 1 or offset < 0:
            raise NodeBadRequestError("'limit' must be at least 1 and 'offset' at least 0")
        _newest: list[dict[str, Any]] = sorted(files, key=lambda f: (f["modified_at"], f["name"]), reverse=True)
        return _newest[offset : offset + limit], len(_newest)

    def page_assetfiles(
        self,
        source: str,
        dataset: str,
        limit: int,
        offset: int = 0,
    ) -> dict[str, Any]:
        self._require_running()
        _, _dataset = self._resolve(source, dataset)
        _items, _total = self._page_of(self._list_files(_dataset, None, None), limit, offset)
        return {"items": _items, "total": _total}

    @staticmethod
    def _retrieve_quality(
        health: PartitionHealth,
        stamp: float,
    ) -> dict[str, Any]:
        _rows: int = health.rows
        _columns: list[dict[str, Any]] = []
        for _c in health.columns:
            _null_rate: float = _c.null_count / _rows if _rows else 0.0
            _columns.append(
                {
                    "name": _c.name,
                    "type": _c.dtype,
                    "null_count": _c.null_count,
                    "null_rate": _null_rate,
                    "complete_rate": 1.0 - _null_rate,
                    "unique_count": _c.unique_count,
                    "is_all_null": _rows > 0 and _c.null_count == _rows,
                    "is_constant": _c.unique_count == 1,
                    "is_unique": _rows > 0 and _c.null_count == 0 and _c.unique_count == _rows,
                }
            )
        return {
            "height": _rows,
            "width": len(_columns),
            "bytes": health.bytes,
            "complete_rows": health.complete_rows,
            "duplicate_rows": health.duplicate_rows,
            "created_at": to_iso(datetime.fromtimestamp(stamp, tz=timezone.utc)),
            "columns": _columns,
        }

    def list_qualities(
        self,
        source: str,
        dataset: str,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
    ) -> list[dict[str, Any]]:
        self._require_running()
        _, _dataset = self._resolve(source, dataset)
        _read: AssetRead = _dataset.asset_read()
        _res: list[dict[str, Any]] = []
        for _file in self._list_files(_dataset, since, until):
            _health: PartitionHealth | None = _read.read_health(_file["location"])
            _quality: dict[str, Any] | None = None
            if _health is not None:
                _quality = self._retrieve_quality(_health, _file["modified_at"])
            # Each item protocol follows fixed structure
            _res.append({"assetfile": _file, "quality": _quality})
        return _res

    def page_qualities(
        self,
        source: str,
        dataset: str,
        limit: int,
        offset: int = 0,
    ) -> dict[str, Any]:
        self._require_running()
        _, _dataset = self._resolve(source, dataset)
        _read: AssetRead = _dataset.asset_read()
        _files, _total = self._page_of(self._list_files(_dataset, None, None), limit, offset)
        _items: list[dict[str, Any]] = []
        for _file in _files:
            _health: PartitionHealth | None = _read.read_health(_file["location"])
            _quality: dict[str, Any] | None = None
            if _health is not None:
                _quality = self._retrieve_quality(_health, _file["modified_at"])
            _items.append({"assetfile": _file, "quality": _quality})
        return {"items": _items, "total": _total}

    def list_definitions(
        self,
        source: str,
        dataset: str,
    ) -> list[dict[str, Any]]:
        self._require_running()
        _, _dataset = self._resolve(source, dataset)
        _layout: AssetLayout = AssetLayout(source=_dataset.source, dataset=_dataset.name)
        _history: AssetDefinitionHistory = AssetDefinitionHistory(_dataset.storage, _layout)
        _versions: list[tuple[str, str]] = _history.versions()

        # A file belongs to the newest version that is not newer than the run that wrote it,
        # so the partitions of a version come from the file names alone.
        # A run that started in the same second as the first version can sort before it, it belongs to it too.
        _partitions: dict[str, list[dict[str, str]]] = {_v[0]: [] for _v in _versions}
        _seen: dict[str, set[tuple[tuple[str, str], ...]]] = {_v[0]: set() for _v in _versions}
        for _file in self._list_files(_dataset, None, None):
            _owner: str | None = _versions[0][0] if _versions else None
            for _run_id, _ in _versions:
                if _run_id <= _file["run_id"]:
                    _owner = _run_id
            if _owner is None:
                continue
            _key = tuple(sorted(_file["partitions"].items()))
            if _key not in _seen[_owner]:
                _seen[_owner].add(_key)
                _partitions[_owner].append(dict(_file["partitions"]))

        _res: list[dict[str, Any]] = []
        for _index, (_run_id, _hash8) in enumerate(_versions):
            _definition: AssetDefinition = AssetDefinition.from_rows(
                self._read_rows(_dataset, _layout.definition_location(_run_id, _hash8))
            )
            _res.append(
                {
                    "fingerprint": _definition.definition_hash,
                    "run_id": _run_id,
                    "is_current": _index == len(_versions) - 1,
                    "columns": [
                        {"name": _c.name, "type": _c.dtype, "description": _c.description, "unit": _c.unit}
                        for _c in _definition.columns
                    ],
                    "partitions": _partitions[_run_id],
                }
            )
        return _res

    @staticmethod
    def _read_rows(
        dataset: BaseDataset,
        location: str,
    ) -> list[dict[str, Any]]:
        return load_rows(dataset.storage.get(location))

    # Run Info

    @staticmethod
    def _retrieve_run_info(
        record: RunRecord,
    ) -> dict[str, Any]:
        _error: str | None = record.error[:_MAX_RUN_ERROR_CHARS] or None
        _duration: float | None = None
        if record.finished_at is not None:
            _duration = (record.finished_at - record.started_at).total_seconds()
        return {
            "id": record.run_id,
            "status": record.status.value,
            "owner": record.owner,
            "mode": record.mode.value,
            "assetfile_count": record.file_count,
            "height": record.row_count,
            "error": _error,
            "started_at": to_iso(record.started_at),
            "finished_at": to_iso(record.finished_at) if record.finished_at is not None else None,
            "duration": _duration,
        }

    @staticmethod
    def _retrieve_event(
        event: PartitionEvent,
        run_id: str,
    ) -> dict[str, Any]:
        _row: dict[str, Any] = event.to_row(run_id)
        # The run is the one asked for
        _row.pop("run_id", None)
        return _row

    def list_runs(
        self,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        self._require_running()
        _statuses: list[str] = [_s.value for _s in RunStatus]
        if status is not None and status not in _statuses:
            raise NodeBadRequestError(f"'status' must be one of {_statuses}")
        if limit is not None and limit < 1:
            raise NodeBadRequestError("'limit' must be at least 1")

        _, _dataset = self._resolve(source, dataset)
        _read: AssetRead = _dataset.asset_read()
        _layout: AssetLayout = AssetLayout(source=_dataset.source, dataset=_dataset.name)

        # Newest day first, stop as soon as the limit is met
        _runs: list[RunRecord] = []
        for _day in run_days(_dataset.storage, _layout):
            for _record in reversed(_read.list_runs([_day])):
                if status is None or _record.status.value == status:
                    _runs.append(_record)
            if limit is not None and len(_runs) >= limit:
                break
        if limit is not None:
            _runs = _runs[:limit]
        return [self._retrieve_run_info(_r) for _r in _runs]

    def get_dataset_run(
        self,
        source: str,
        dataset: str,
        id: str,
    ) -> dict[str, Any]:
        self._require_running()
        _, _dataset = self._resolve(source, dataset)
        # A malformed id names no run
        try:
            Run(run_id=id)
        except ValueError:
            _msg: str = f"Run '{id}' not found on '{source}.{dataset}'"
            raise NodeRunNotFoundError(_msg) from None
        _read: AssetRead = _dataset.asset_read()
        _record: RunRecord | None = _read.read_run(id)
        if _record is None:
            _msg: str = f"Run '{id}' not found on '{source}.{dataset}'"
            raise NodeRunNotFoundError(_msg)
        _info: dict[str, Any] = self._retrieve_run_info(_record)
        _info["events"] = [self._retrieve_event(_e, id) for _e in _read.read_events(id)]
        return _info

    # --------------------------------------------------
    # Run
    # --------------------------------------------------

    def submit_dataset_run(
        self,
        source: str,
        dataset: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_running()
        if params is not None and not isinstance(params, dict):
            raise NodeBadRequestError("'params' must be a JSON object")

        _vault, _source = self._resolve_source(source)
        _dataset: BaseDataset = self._resolve_dataset(_source, dataset)
        _key: tuple[str, str] = (_source.name, _dataset.name)
        self._reserve(_source, _key)

        _run: Run = Run.new()
        _started: bool = False
        try:
            # The record is written before the thread starts, so the id is pollable at once
            # the run starts it again, a redrive of the same id replaces the record
            _record: RunRecord = _dataset.asset_write().start_run(_run, _dataset.owner, _dataset.write_mode)
            _started = True
            self._pool_of(_source).submit(
                self._execute,
                _dataset,
                _run,
                params,
                _key,
            )
        except BaseException as e:
            if _started:
                self._fail_quietly(_dataset, _run, e)
            self._release(_key)
            raise
        return self._retrieve_run_info(_record)

    def _reserve(
        self,
        source: BaseSource,
        key: tuple[str, str],
    ) -> None:
        with self._run_lock:
            # Do not allow the same dataset to run concurrently
            if key in self._active:
                _msg: str = f"Dataset '{key[0]}.{key[1]}' is already running"
                raise NodeBusyError(_msg)

            # Check if the source has reached its maximum number of concurrent runs
            # Gather all currently running sources
            _running: set[str] = set()
            for _s, _ in self._active:
                _running.add(_s)
            _of_source: int = sum(1 for _s, _ in self._active if _s == source.name)
            if _of_source >= source.max_threads:
                _msg: str = f"Source '{source.name}' is at its limit of {source.max_threads} running dataset(s)"
                raise NodeBusyError(_msg)

            # Check if the node has reached its maximum number of concurrent sources
            _max_threads: int = self.setting.max_threads
            if source.name not in _running and len(_running) >= _max_threads:
                _msg: str = f"Node is at its limit of {_max_threads} running source(s)"
                raise NodeBusyError(_msg)
            self._active.add(key)

    def _release(
        self,
        key: tuple[str, str],
    ) -> None:
        with self._run_lock:
            self._active.discard(key)

    def _pool_of(
        self,
        source: BaseSource,
    ) -> ThreadPoolExecutor:
        with self._run_lock:
            _pool: ThreadPoolExecutor | None = self._run_pools.get(source.name)
            if _pool is None:
                _pool = ThreadPoolExecutor(
                    max_workers=source.max_threads,
                    thread_name_prefix=f"run-{source.name}",
                )
                self._run_pools[source.name] = _pool
            return _pool

    def _execute(
        self,
        dataset: BaseDataset,
        run: Run,
        params: dict[str, Any] | None,
        key: tuple[str, str],
    ) -> None:
        try:
            dataset.run(params=params, run=run)
        except Exception as e:
            # A failed step is already recorded
            # logged by `run`, only a failure outside the steps lands here
            if not self._is_finished(dataset, run):
                self._fail_quietly(dataset, run, e)
        finally:
            self._release(key)

    @staticmethod
    def _is_finished(
        dataset: BaseDataset,
        run: Run,
    ) -> bool:
        try:
            _record: RunRecord | None = dataset.asset_read().read_run(run.run_id)
        except Exception:
            return False
        return _record is not None and _record.status != RunStatus.RUNNING

    def _fail_quietly(
        self,
        dataset: BaseDataset,
        run: Run,
        error: BaseException,
    ) -> None:
        _meta: dict[str, Any] = {
            "dataset": dataset.name,
            "run": run.run_id,
            "error": type(error).__name__,
        }
        try:
            dataset.asset_write().fail_run(run, f"{type(error).__name__}: {error}")
        except Exception as e:
            # The record stays running until the next start of the node fails it
            _meta["record_error"] = type(e).__name__
        self.log.warning(f"dataset run failed: {dataset.name}", metadata=_meta)

    def _wait_runs(self) -> None:
        with self._run_lock:
            _pools: list[ThreadPoolExecutor] = list(self._run_pools.values())
            self._run_pools.clear()
        for _pool in _pools:
            _pool.shutdown(wait=True)

    def _recover_runs(self) -> None:
        # Fail the runs a previous process of this node left running, nothing of ours is running yet
        for _, _source in self._sources.values():
            for _dataset in _source.list_datasets():
                _name: str = f"{_source.name}.{_dataset.name}"
                if _dataset.owner != self._node:
                    continue
                try:
                    _recovered: list[RunRecord] = _dataset.fail_interrupted()
                except Exception as e:
                    # One unreadable vault must not keep the node from starting
                    self.log.warning(
                        f"cannot recover runs: {_name}",
                        metadata={
                            "dataset": _name,
                            "error": type(e).__name__,
                        },
                    )
                    continue
                if _recovered:
                    self.log.warning(
                        f"recovered {len(_recovered)} interrupted run(s): {_name}",
                        metadata={"dataset": _name, "runs": [_r.run_id for _r in _recovered]},
                    )

    # --------------------------------------------------
    # Manifest
    # --------------------------------------------------

    def refresh_manifests(self) -> list[str]:
        _written: list[str] = []
        for _vault in self._vaults.values():
            try:
                _rows = write_manifest(_vault)
            except Exception as e:
                # The manifest is a cache, a vault that cannot be written now is tried again at the next refresh
                self.log.warning(
                    f"cannot write the manifest: {_vault.name}",
                    metadata={"vault": _vault.name, "error": type(e).__name__},
                )
                continue
            _written.append(_vault.name)
            _failed: int = sum(1 for _r in _rows if _r["error"])
            if _failed:
                self.log.warning(
                    f"manifest of {_vault.name} has {_failed} dataset(s) that could not be read",
                    metadata={"vault": _vault.name, "datasets": [_r["dataset"] for _r in _rows if _r["error"]]},
                )
        return _written

    def _refresh_manifests_every(
        self,
        interval: float,
    ) -> None:
        while not self._manifest_stop.wait(interval):
            self.refresh_manifests()

    # --------------------------------------------------
    # Machine
    # --------------------------------------------------

    def list_machine_snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]:
        self._require_running()
        # `not > 0` also rejects NaN
        if hours is not None and not hours > 0:
            raise NodeBadRequestError("'hours' must be greater than 0")
        return self._machine.list_snapshots(hours)

    # --------------------------------------------------
    # DRA
    # --------------------------------------------------

    def query(
        self,
        caller: Principal,
        sql: str,
    ) -> DRADataResult:
        self._require_running()
        _meta: dict[str, Any] = {
            "caller": caller.name,
            "sql": sql[:500],  # Log only the first 500 characters of the SQL query
        }
        _started = time.monotonic()
        _stage = "acquire"
        try:
            with self._pool.lease(caller.name) as _session:
                _meta["session_id"] = _session.session_id
                _meta["session_age_s"] = round(time.monotonic() - _session.created_at_monotonic, 2)
                _stage = "refresh"
                self._refresh_session(_session)
                _stage = "query"
                _res: DRADataResult = _session.query(sql)
        except DRAError as e:
            _meta["error"] = type(e).__name__
            _meta["stage"] = _stage
            _meta["duration_ms"] = round((time.monotonic() - _started) * 1000, 2)
            # Engine messages may contain URLs, credentials or data values.
            if e.__cause__ is not None:
                _meta["cause"] = type(e.__cause__).__name__
            if _stage == "query":
                _meta["mounts"] = len(_session.names)
            self.log.info(
                f"query failed: {caller.name}",
                metadata=_meta,
            )
            raise

        self.log.info(
            f"query ok: {caller.name}",
            metadata=_meta,
            metrics={
                "rows": len(_res.rows),
                "elapsed_ms": _res.elapsed_ms,
            },
        )
        return _res

    def reset_sessions(self) -> None:
        self._pool.reset()

    def _refresh_session(
        self,
        session: DRASession,
    ) -> None:
        _interval: float = self.setting.dra.refresh_interval_seconds
        if not session.has_secrets:
            # Session has no secrets, nothing to refresh
            return

        if time.monotonic() - session.refreshed_at < _interval:
            # Session was refreshed recently, no need to refresh again
            return

        try:
            _mounts: dict[str, DRAMount] = {}
            for _name in session.names:
                _source, _, _dataset = _name.partition(".")
                _vault, _dataset_object = self._resolve(_source, _dataset)
                _mounts[_name] = dataset_mount(_vault, _dataset_object)
            session.refresh(_mounts)
        except DRAError:
            raise
        except Exception as e:
            # What the credential provider says may hold secrets, only the type goes on
            _msg: str = f"cannot refresh credentials: {type(e).__name__}"
            raise DRARefreshError(_msg) from None

    def _build_session(self) -> DRASession:
        _started = time.monotonic()
        _limits: DRALimits = DRALimits.from_dict(self.setting.dra.export())
        _mounts: dict[str, DRAMount] = self._mounts()
        _session = DRASession(
            mounts=_mounts,
            limits=_limits,
        )
        self.log.info(
            "DRA session built",
            metadata={
                "limits": _limits.export(),
                "mounts": len(_mounts),
                "session_id": _session.session_id,
                "build_ms": round((time.monotonic() - _started) * 1000, 2),
                "datasets": sorted(_mounts),
            },
        )
        return _session

    def _log_session_closed(
        self,
        caller: str,
        reason: str,
    ) -> None:
        self.log.info(
            f"session closed: {caller}",
            metadata={
                "caller": caller,
                "reason": reason,
            },
        )

    def _mounts(self) -> dict[str, DRAMount]:
        _res: dict[str, DRAMount] = {}
        for _vault, _source in self._sources.values():
            for _dataset in _source.list_datasets():
                # A view over no files cannot be created
                if not _dataset.asset_read().list_files():
                    continue
                _res[f"{_source.name}.{_dataset.name}"] = dataset_mount(_vault, _dataset)
        return _res
