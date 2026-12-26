from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, ClassVar

import yaml
from fortress_region import Fortress
from fortress_region.protocol import (
    AssetDefinitionHistory,
    AssetLayout,
    AssetLayoutParse,
    AssetRead,
    Kind,
    PartitionHealth,
    Run,
    RunRecord,
    RunStatus,
    Tier,
)
from fortress_region.vault.vault_manifest import VaultManifest

from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.mount._common import BaseMount, DRAMount, MountFactory
from fortress_app.setting import FortressSetting, VaultSetting


@dataclass(frozen=True)
class _Vault:
    setting: VaultSetting
    fortress: Fortress
    mount: BaseMount

    @property
    def region(self) -> str:
        return self.setting.region or self.setting.filesystem


class NodeCatalog:
    """
    What the vaults of a node hold, read from the files alone, no dataset code and no writes.

    A source is a folder under `sources/` of a vault, several vaults may hold a source of the same name, so a
    dataset is addressed by vault, source and name.
    The manifest the engine writes after every run is used when present, else it is built from the files.
    Both are cached for `cache_seconds`.
    A manifest built from the files is logged once per source, again when its unreadable datasets change.

    Args:
    ----------
        vaults (list[VaultSetting]):
            The vaults of the node.
        cache_seconds (float):
            How long a source list or a manifest is reused.
        logger (logging.Logger | None):
            Where the manifest events go, default is the `fortress.catalog` logger.

    Methods:
    ----------
        sources() -> list[dict]:
            Every source of every vault with its region, dataset count and the datasets whose last run failed.
        datasets(source=None) -> list[dict]:
            Summary of the datasets, of the sources of this name when given.
        dataset(vault, source, dataset) -> dict:
            Columns, definition versions, ranges and quality of one dataset.
        runs(vault, source, dataset, status=None, limit=20) -> list[dict]:
            Run records, newest first.
        run(vault, source, dataset, run_id) -> dict:
            One record with its events and files.
        records(vault, source, dataset, since) -> list[RunRecord]:
            Records of the runs started since, newest first.
        latest_success(vault, source, dataset, before) -> RunRecord | None:
            The newest successful run started before the run `before`.
        partitions_of(vault, source, dataset, run_id) -> list[str]:
            Partitions of the files a run wrote.
        dataset_names(vault, source) -> list[str]:
            Datasets of a source, empty when there is no such source.
        directories() -> list[str]:
            Compact folders of every dataset, what a query session may read.
        mounts(sql) -> list[DRAMount]:
            The datasets a statement names, as their current compact snapshot.
        secrets() -> dict[str, DRASecret]:
            Current credentials of the vaults that need them.

    """

    # ---------- Class variables ----------
    _word: ClassVar[re.Pattern[str]] = re.compile(r"[a-z_][a-z0-9_]*")
    _max_runs: ClassVar[int] = 200
    _max_lookback_days: ClassVar[int] = 62

    # ---------- Instance variables ----------
    cache_seconds: float
    _vaults: list[_Vault]
    _cache: dict[str, tuple[float, Any]]
    _lock: threading.RLock
    _logger: logging.Logger
    _built: dict[tuple[str, str], dict[str, str]]

    def __init__(
        self,
        vaults: list[VaultSetting],
        cache_seconds: float = 60,
        logger: logging.Logger | None = None,
    ) -> None:
        self.cache_seconds = cache_seconds
        self._logger = logger or logging.getLogger("fortress.catalog")
        # Errors last logged of the sources whose manifest is built here
        self._built = {}
        self._vaults = []
        for _setting in vaults:
            _mount: BaseMount = MountFactory.load(_setting)
            _fortress: Fortress = Fortress(
                filesystem=_setting.filesystem,
                bucket=_setting.bucket,
                prefix=_setting.prefix,
                identity=_mount.identity(),
                region=_setting.region,
                endpoint=_setting.endpoint,
                in_vpc=_setting.in_vpc,
            )
            self._vaults.append(
                _Vault(
                    setting=_setting,
                    fortress=_fortress,
                    mount=_mount,
                )
            )
        self._cache = {}
        self._lock = threading.RLock()

    # ---------- Properties ----------
    @property
    def default_vault(self) -> str:
        """The first fortress vault, what a schedule without `vault` writes."""
        return next(_v.setting.name for _v in self._vaults if isinstance(_v.setting, FortressSetting))

    # ---------- Public methods ----------
    def invalidate(self) -> None:
        """Read the vaults again on the next call."""
        with self._lock:
            self._cache.clear()

    def sources(self) -> list[dict[str, Any]]:
        _result: list[dict[str, Any]] = []
        for (_vault_name, _name), _vault in sorted(self._source_map().items()):
            _entries: dict[str, dict] = self._manifest(_vault_name, _name)["datasets"]
            _result.append(
                {
                    "name": _name,
                    "vault": _vault_name,
                    "region": _vault.region,
                    "dataset_count": len(_entries),
                    "failed": sorted(
                        _d for _d, _e in _entries.items() if (_e.get("last_run") or {}).get("status") == "failed"
                    ),
                }
            )
        return _result

    def datasets(
        self,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        _keys: list[tuple[str, str]] = sorted(_k for _k in self._source_map() if source is None or _k[1] == source)
        if source is not None and not _keys:
            raise NodeNotFoundError(f"no source {source!r}")
        _result: list[dict[str, Any]] = []
        for _vault, _source in _keys:
            for _dataset, _entry in sorted(self._manifest(_vault, _source)["datasets"].items()):
                _result.append(
                    self._summary(
                        _vault,
                        _source,
                        _dataset,
                        _entry,
                    )
                )
        return _result

    def dataset(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        _entry: dict[str, Any] = self._entry(vault, source, dataset)
        _vault: _Vault = self._vault_of(vault, source)
        _layout: AssetLayout = self._layout(source, dataset)
        _history: AssetDefinitionHistory = AssetDefinitionHistory(
            _vault.fortress.storage,
            _layout,
        )
        _definitions: list[dict[str, Any]] = []
        for _run_id, _hash in _history.versions():
            _definition = _history.read(_run_id, _hash)
            _definitions.append(
                {
                    "run_id": _run_id,
                    "hash": _hash,
                    "columns": [{"name": _c.name, "dtype": _c.dtype} for _c in _definition.columns],
                    "partitions": list(_definition.partitions),
                }
            )
        return {
            **self._summary(vault, source, dataset, _entry),
            "columns": _entry.get("columns", []),
            "definitions": _definitions,
            "quality": self._quality(vault, source, dataset),
        }

    def runs(
        self,
        vault: str,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        self._entry(vault, source, dataset)
        if status is not None and status not in {_s.value for _s in RunStatus}:
            raise NodeBadRequestError(f"status must be one of {', '.join(RunStatus)}")
        if not 1 <= limit <= self._max_runs:
            raise NodeBadRequestError(f"limit must be between 1 and {self._max_runs}")

        _vault: _Vault = self._vault_of(vault, source)
        _layout: AssetLayout = self._layout(source, dataset)
        _result: list[dict[str, Any]] = []
        _read: AssetRead = self._read(_vault, source, dataset)
        for _run_id in self._record_locations(
            _vault,
            _layout,
            _layout.kind_path(Kind.RUNS),
        ):
            _record: RunRecord | None = _read.read_run(_run_id)
            if _record is None or (status is not None and _record.status != status):
                continue
            _result.append(_record.to_rows()[0])
            if len(_result) == limit:
                break
        return _result

    def run(
        self,
        vault: str,
        source: str,
        dataset: str,
        run_id: str,
    ) -> dict[str, Any]:
        self._entry(vault, source, dataset)
        _missing: str = f"no run {run_id!r} of {vault}.{source}.{dataset}"
        try:
            Run(run_id=run_id)
        except ValueError:
            raise NodeNotFoundError(_missing) from None
        _read: AssetRead = self._read(self._vault_of(vault, source), source, dataset)
        _record: RunRecord | None = _read.read_run(run_id)
        if _record is None:
            raise NodeNotFoundError(_missing)
        return {
            **_record.to_rows()[0],
            "events": [_e.to_row(run_id) for _e in _read.read_events(run_id)],
            "files": [
                {"partition": _f.partition, "rows": _f.rows, "bytes": _f.bytes} for _f in _read.read_files(run_id)
            ],
        }

    def records(
        self,
        vault: str,
        source: str,
        dataset: str,
        since: datetime,
    ) -> list[RunRecord]:
        if (vault, source) not in self._source_map():
            return []
        _vault: _Vault = self._vault_of(vault, source)
        _layout: AssetLayout = self._layout(source, dataset)
        _floor: str = since.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _read: AssetRead = self._read(_vault, source, dataset)
        _result: list[RunRecord] = []
        _day: datetime = datetime.now(timezone.utc)
        _oldest: datetime = max(
            since.astimezone(timezone.utc),
            _day - timedelta(days=self._max_lookback_days),
        )
        while _day.date() >= _oldest.date():
            for _run_id in self._record_locations(
                _vault,
                _layout,
                _layout.run_path(_day.strftime("%Y-%m-%d")),
            ):
                if _run_id >= _floor:
                    _record: RunRecord | None = _read.read_run(_run_id)
                    if _record is not None:
                        _result.append(_record)
            _day -= timedelta(days=1)
        return _result

    def latest_success(
        self,
        vault: str,
        source: str,
        dataset: str,
        before: RunRecord,
    ) -> RunRecord | None:
        _vault: _Vault = self._vault_of(vault, source)
        _layout: AssetLayout = self._layout(source, dataset)
        _read: AssetRead = self._read(_vault, source, dataset)
        for _run_id in self._record_locations(
            _vault,
            _layout,
            _layout.kind_path(Kind.RUNS),
        ):
            # Run ids are to the second, so the start time decides
            if _run_id == before.run_id:
                continue
            _record: RunRecord | None = _read.read_run(_run_id)
            if _record is not None and _record.status == RunStatus.SUCCESS and _record.started_at < before.started_at:
                return _record
        return None

    def partitions_of(
        self,
        vault: str,
        source: str,
        dataset: str,
        run_id: str,
    ) -> list[str]:
        _read: AssetRead = self._read(self._vault_of(vault, source), source, dataset)
        return [_f.partition for _f in _read.read_files(run_id) if _f.partition]

    def dataset_names(
        self,
        vault: str,
        source: str,
    ) -> list[str]:
        if (vault, source) not in self._source_map():
            return []
        return sorted(self._manifest(vault, source)["datasets"])

    def directories(self) -> list[str]:
        return [
            _vault.mount.directory(_source, _dataset)
            for (_name, _source), _vault in self._source_map().items()
            for _dataset in self._manifest(_name, _source)["datasets"]
        ]

    def mounts(
        self,
        sql: str,
    ) -> list[DRAMount]:
        _words: set[str] = set(self._word.findall(sql.lower()))
        _mounts: list[DRAMount] = []
        for (_name, _source), _vault in self._source_map().items():
            if _name not in _words or _source not in _words:
                continue
            for _dataset in self._manifest(_name, _source)["datasets"]:
                if _dataset not in _words:
                    continue
                # The snapshot is read on every query, compaction replaces files while sessions live
                _files: list[str] = [
                    _f.location
                    for _f in AssetRead(
                        _vault.fortress.storage,
                        self._layout(_source, _dataset, Tier.COMPACT),
                    ).read_snapshot()
                ]
                _mounts.append(_vault.mount.mount(_name, _source, _dataset, _files))
        return _mounts

    def secrets(self) -> dict[str, Any]:
        _result: dict[str, Any] = {}
        for _index, _vault in enumerate(self._vaults):
            _secret = _vault.mount.secret()
            if _secret is not None:
                _result[f"dra_s3_{_index}"] = _secret
        return _result

    # ---------- Private methods ----------
    def _cached(
        self,
        key: str,
        build: Any,
    ) -> Any:
        with self._lock:
            _hit: tuple[float, Any] | None = self._cache.get(key)
        if _hit is not None and time.monotonic() - _hit[0] < self.cache_seconds:
            return _hit[1]
        _value: Any = build()
        with self._lock:
            self._cache[key] = (time.monotonic(), _value)
        return _value

    def _source_map(self) -> dict[tuple[str, str], _Vault]:
        def _build() -> dict[tuple[str, str], _Vault]:
            _map: dict[tuple[str, str], _Vault] = {}
            for _vault in self._vaults:
                _allowed: list[str] | None = _vault.setting.sources
                for _name in _vault.fortress.storage.list_folders("sources"):
                    if _allowed is not None and _name not in _allowed:
                        continue
                    _map[(_vault.setting.name, _name)] = _vault
            return _map

        return self._cached("sources", _build)

    def _vault_of(
        self,
        vault: str,
        source: str,
    ) -> _Vault:
        _vault: _Vault | None = self._source_map().get((vault, source))
        if _vault is None:
            raise NodeNotFoundError(f"no source {vault}.{source}")
        return _vault

    def _manifest(
        self,
        vault: str,
        source: str,
    ) -> dict[str, Any]:
        _vault: _Vault = self._vault_of(vault, source)

        def _build() -> dict[str, Any]:
            try:
                try:
                    _text: bytes = _vault.fortress.storage.get(VaultManifest.location(source))
                except FileNotFoundError:
                    return self._build_manifest(_vault, source)
                self._built.pop((vault, source), None)
                return yaml.safe_load(_text)
            except Exception:
                self._logger.error(
                    f"catalog manifest failed: {source}",
                    extra={"metadata": {"vault": _vault.setting.name}},
                    exc_info=True,
                )
                raise

        return self._cached(f"manifest:{vault}/{source}", _build)

    def _build_manifest(
        self,
        vault: _Vault,
        source: str,
    ) -> dict[str, Any]:
        _started: float = time.perf_counter()
        _manifest: dict[str, Any] = VaultManifest.build(
            vault.fortress.storage,
            source,
        )
        _errors: dict[str, str] = {_d: _e["error"] for _d, _e in _manifest["datasets"].items() if "error" in _e}
        _key: tuple[str, str] = (vault.setting.name, source)
        if self._built.get(_key) != _errors:
            self._built[_key] = _errors
            self._logger.log(
                logging.WARNING if _errors else logging.INFO,
                f"catalog manifest built from files: {source}",
                extra={
                    "metadata": {
                        "vault": vault.setting.name,
                        "datasets": len(_manifest["datasets"]),
                        "errors": _errors,
                        "duration_ms": round((time.perf_counter() - _started) * 1000, 2),
                    }
                },
            )
        return _manifest

    def _entry(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        _entry: dict[str, Any] | None = self._manifest(vault, source)["datasets"].get(dataset)
        if _entry is None:
            raise NodeNotFoundError(f"no dataset {vault}.{source}.{dataset}")
        return _entry

    def _summary(
        self,
        vault: str,
        source: str,
        dataset: str,
        entry: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "vault": vault,
            "source": source,
            "dataset": dataset,
            "region": self._vault_of(vault, source).region,
            "description": entry.get("description", ""),
            "frequency": entry.get("frequency", ""),
            "partitions": entry.get("partitions", []),
            "queryable": "compact" in entry,
            "origin": entry.get("origin"),
            "compact": entry.get("compact"),
            "last_run": entry.get("last_run"),
            "last_success": entry.get("last_success"),
            "error": entry.get("error"),
        }

    def _quality(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any] | None:
        _read: AssetRead = AssetRead(
            self._vault_of(vault, source).fortress.storage,
            self._layout(source, dataset, Tier.COMPACT),
        )
        _healths: list[PartitionHealth] = [
            _h for _f in _read.read_snapshot() if (_h := _read.read_health(_f.location)) is not None
        ]
        _rows: int = sum(_h.rows for _h in _healths)
        if not _rows:
            return None
        _nulls: dict[str, int] = {}
        for _health in _healths:
            for _column in _health.columns:
                _nulls[_column.name] = _nulls.get(_column.name, 0) + _column.null_count
        return {
            "rows": _rows,
            "complete_rows": sum(_h.complete_rows for _h in _healths),
            # Counted within each file, the same row in two files is not seen
            "duplicate_rows": sum(_h.duplicate_rows for _h in _healths),
            "null_rates": {_n: round(_c / _rows, 6) for _n, _c in sorted(_nulls.items())},
        }

    @staticmethod
    def _layout(
        source: str,
        dataset: str,
        tier: Tier = Tier.ORIGIN,
    ) -> AssetLayout:
        return AssetLayout(
            source=source,
            dataset=dataset,
            tier=tier,
        )

    def _read(
        self,
        vault: _Vault,
        source: str,
        dataset: str,
    ) -> AssetRead:
        return AssetRead(
            vault.fortress.storage,
            self._layout(source, dataset),
        )

    @staticmethod
    def _record_locations(
        vault: _Vault,
        layout: AssetLayout,
        folder: str,
    ) -> list[str]:
        # Run ids of the records under the folder, newest first, the files and events objects beside them skipped
        _run_ids: list[str] = []
        for _object in vault.fortress.storage.list_objects(folder):
            try:
                _run_id: str = AssetLayoutParse.parse(_object.location).run_id
            except ValueError:
                continue
            if layout.run_location(_run_id) == _object.location:
                _run_ids.append(_run_id)
        return sorted(_run_ids, reverse=True)
