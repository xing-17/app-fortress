from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, ClassVar

from fortress_region import Fortress, FortressMirror
from fortress_region.protocol.asset.asset_mirror import AssetMirror

from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.mount._common import MountFactory
from fortress_app.setting import LocationSetting, MirrorSetting, VaultSetting


class MirrorBoard:
    """
    The mirror vaults of a node, synced from their upstream in the background.

    With `every_hours` a mirror is synced by itself, the first time included, and a failed sync is tried again
    sooner: after 5 minutes, then twice as long each time, at most `every_hours`.

    Args:
    ----------
        node (str):
            Name of the node.
        vaults (list[VaultSetting]):
            The vaults of the node, the `MirrorSetting` ones are synced.
        work_dir (Path):
            Where the outcome of the last sync of each mirror is kept.
        logger (logging.Logger):
            Where syncs are reported.
        on_synced (Callable[[], None]):
            Called when the files of a mirror changed.

    Methods:
    ----------
        check() -> None:
            Raise ValueError when the `kind`, `tier` or `upstream` of a vault contradicts what its storage holds.
            A vault that cannot be reached is only reported.
        list() -> list[dict]:
            Every mirror with its upstream, tier and last or running sync.
        sync(vault) -> None:
            Start a sync in the background, one at a time per vault.
        sync_due(now=None) -> None:
            Start the syncs `every_hours` asks for.
        wait(vault, timeout=None) -> None:
            Wait for the running sync of a vault.
        start() -> None / stop() -> None:
            Start and stop the interval syncs.

    """

    # ---------- Class variables ----------
    _tick_seconds: ClassVar[float] = 60.0
    _retry_seconds: ClassVar[float] = 300.0
    _max_errors: ClassVar[int] = 20

    # ---------- Instance variables ----------
    node: str
    _all: list[VaultSetting]
    _vaults: dict[str, MirrorSetting]
    _work_dir: Path
    _logger: logging.Logger
    _on_synced: Callable[[], None]
    _last: dict[str, dict[str, Any]]
    _running: dict[str, dict[str, Any]]
    _threads: dict[str, threading.Thread]
    _lock: threading.Lock
    _stopped: threading.Event

    def __init__(
        self,
        node: str,
        vaults: list[VaultSetting],
        work_dir: Path,
        logger: logging.Logger,
        on_synced: Callable[[], None],
    ) -> None:
        self.node = node
        self._all = list(vaults)
        self._vaults = {_v.name: _v for _v in vaults if isinstance(_v, MirrorSetting)}
        self._work_dir = work_dir
        self._logger = logger
        self._on_synced = on_synced
        self._last = {_name: self._load(_name) for _name in self._vaults}
        self._running = {}
        self._threads = {}
        self._lock = threading.Lock()
        self._stopped = threading.Event()

    # ---------- Public methods ----------
    def check(self) -> None:
        for _vault in self._all:
            try:
                _storage = FortressMirror(**self._location(_vault)).storage
                _marker: dict[str, Any] | None = AssetMirror.read(_storage)
                _own: bool = (
                    _marker is None and isinstance(_vault, MirrorSetting) and bool(_storage.list_folders("sources"))
                )
            except Exception as e:
                self._logger.warning(f"vault not checked: {_vault.name}: {type(e).__name__}")
                continue
            self._reconcile(_vault, _marker, _own)

    def start(self) -> None:
        if any(_v.every_hours for _v in self._vaults.values()):
            threading.Thread(target=self._schedule, name="mirror-schedule", daemon=True).start()

    def stop(self) -> None:
        self._stopped.set()

    def list(self) -> list[dict[str, Any]]:
        _result: list[dict[str, Any]] = []
        for _name, _vault in self._vaults.items():
            with self._lock:
                _running: bool = _name in self._running
                _run: dict[str, Any] = dict(self._running.get(_name) or self._last[_name])
            _upstream: LocationSetting = _vault.upstream
            _result.append(
                {
                    "status": "never synced",
                    "errors": [],
                    **_run,
                    "vault": _name,
                    "upstream": f"{_upstream.filesystem}://{_upstream.bucket}/{_upstream.prefix}".rstrip("/"),
                    "tier": _vault.tier,
                    "every_hours": _vault.every_hours,
                    "running": _running,
                }
            )
        return _result

    def sync(
        self,
        vault: str,
    ) -> None:
        if vault not in self._vaults:
            raise NodeNotFoundError(f"no mirror vault {vault!r}")
        with self._lock:
            if vault in self._running:
                raise NodeBadRequestError(f"{vault} is already syncing")
            _state: dict[str, Any] = {
                "status": "running",
                "started_at": self._now(),
                "finished_at": None,
                "source": "",
                "datasets": 0,
                "copied": 0,
                "bytes": 0,
                "errors": [],
            }
            self._running[vault] = _state
            self._threads[vault] = threading.Thread(
                target=self._sync,
                args=(vault, _state),
                name=f"mirror-{vault}",
                daemon=True,
            )
        self._threads[vault].start()

    def sync_due(
        self,
        now: datetime | None = None,
    ) -> None:
        _now: datetime = now or datetime.now(timezone.utc)
        for _name, _vault in self._vaults.items():
            if _vault.every_hours is None or _name in self._running:
                continue
            try:
                _finished: str | None = self._last[_name].get("finished_at")
                if _finished and datetime.fromisoformat(_finished) + self._delay(_name) > _now:
                    continue
                self.sync(_name)
            except Exception as e:
                self._logger.warning(f"mirror schedule failed: {_name}: {type(e).__name__}")

    def wait(
        self,
        vault: str,
        timeout: float | None = None,
    ) -> None:
        _thread: threading.Thread | None = self._threads.get(vault)
        if _thread is not None:
            _thread.join(timeout)

    # ---------- Private methods ----------
    def _schedule(self) -> None:
        self.sync_due()
        while not self._stopped.wait(self._tick_seconds):
            self.sync_due()

    # Time from the last sync to the next one
    def _delay(
        self,
        vault: str,
    ) -> timedelta:
        _interval: timedelta = timedelta(hours=self._vaults[vault].every_hours)
        _failures: int = self._last[vault].get("failures", 0)
        if not _failures:
            return _interval
        return min(timedelta(seconds=self._retry_seconds * 2 ** min(_failures - 1, 16)), _interval)

    def _reconcile(
        self,
        vault: VaultSetting,
        marker: dict[str, Any] | None,
        own_data: bool,
    ) -> None:
        if not isinstance(vault, MirrorSetting):
            if marker is not None:
                raise ValueError(f"vault {vault.name}: holds a mirror of {marker['upstream']}, set `kind: mirror`")
            return
        if marker is None:
            if own_data:
                raise ValueError(f"vault {vault.name}: holds data of its own, a mirror starts empty")
            # The copy was removed since it was last synced
            if self._last[vault.name].get("status") == "succeeded":
                self._last[vault.name] = {}
            return
        _upstream: str = Fortress(**self._location(vault.upstream)).uri
        if (marker["upstream"], marker["tier"]) != (_upstream, vault.tier):
            raise ValueError(
                f"vault {vault.name}: holds a {marker['tier']!r} mirror of {marker['upstream']}, the setting asks "
                f"for {vault.tier!r} of {_upstream}; restore the setting or remove the copy"
            )

    def _sync(
        self,
        vault: str,
        state: dict[str, Any],
    ) -> None:
        _setting: MirrorSetting = self._vaults[vault]
        self._logger.info(f"mirror sync started: {vault} ({_setting.tier})")
        try:
            _upstream: Fortress = Fortress(**self._location(_setting.upstream))
            _mirror: FortressMirror = FortressMirror(tier=_setting.tier, **self._location(_setting))
            if AssetMirror.read(_mirror.storage) is None:
                _mirror.init(_upstream)
            _sources: list[str] = _setting.sources or sorted(_upstream.storage.list_folders("sources"))
            for _source in _sources:
                state["source"] = _source
                for _done in _mirror.pull(_upstream, source=_source):
                    state["datasets"] += 1
                    state["copied"] += _done.copied
                    state["bytes"] += _done.bytes
                    if _done.error and len(state["errors"]) < self._max_errors:
                        state["errors"].append(f"{_done.source}.{_done.dataset}: {_done.error}")
                self._on_synced()
            state["status"] = "failed" if state["errors"] else "succeeded"
        except Exception as e:
            state["status"] = "failed"
            state["errors"].append(f"{type(e).__name__}: {e}"[:500])
            self._logger.exception(f"mirror sync crashed: {vault}")
        finally:
            state["source"] = ""
            state["finished_at"] = self._now()
            _failures: int = self._last[vault].get("failures", 0)
            state["failures"] = 0 if state["status"] == "succeeded" else _failures + 1
            self._save(vault, state)
            self._on_synced()
            with self._lock:
                self._last[vault] = state
                del self._running[vault]
            self._logger.info(f"mirror sync {state['status']}: {vault}, {state['copied']} files copied")

    def _path(
        self,
        vault: str,
    ) -> Path:
        return self._work_dir / f"{vault}.json"

    def _load(
        self,
        vault: str,
    ) -> dict[str, Any]:
        try:
            return json.loads(self._path(vault).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(
        self,
        vault: str,
        state: dict[str, Any],
    ) -> None:
        try:
            self._work_dir.mkdir(parents=True, exist_ok=True)
            self._path(vault).write_text(json.dumps(state), encoding="utf-8")
        except OSError as e:
            self._logger.warning(f"mirror state not saved: {vault}: {type(e).__name__}")

    @staticmethod
    def _location(
        vault: LocationSetting,
    ) -> dict[str, Any]:
        return {
            "filesystem": vault.filesystem,
            "bucket": vault.bucket,
            "prefix": vault.prefix,
            "identity": MountFactory.load(vault).identity(),
            "region": vault.region,
            "endpoint": vault.endpoint,
            "in_vpc": vault.in_vpc,
        }

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()
