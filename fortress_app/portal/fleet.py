from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar

from fortress_app.errors import NodeBadRequestError, PeerOutdatedError, PeerUnauthorizedError
from fortress_app.peer import BasePeer


@dataclass(kw_only=True)
class NodeView:
    """
    What is known of a node, kept while it does not answer.

    Attributes:
    ----------
        name (str):
            Node name.
        description (str):
            What the AI and the web are told about it.
        endpoint (str):
            Where it is, "" for this node.
        reachable (bool):
            Whether the last look was answered.
        error (str):
            Why not.
        updated_at (str | None):
            When the status and datasets were read, None when never.
        status (dict):
            See `NodeService.status`.
        datasets (list[dict]):
            See `NodeService.datasets`.
        details (dict[str, dict]):
            Dataset details read so far, by `vault.source.dataset`.

    """

    name: str
    description: str = ""
    endpoint: str = ""
    reachable: bool = False
    error: str = "not checked yet"
    updated_at: str | None = None
    status: dict[str, Any] = field(default_factory=dict)
    datasets: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def checked(self) -> bool:
        return self.error != "not checked yet"

    @property
    def regions(self) -> list[str]:
        return self.status.get("regions", [])

    @property
    def vaults(self) -> list[dict[str, Any]]:
        # A node that does not list its vaults yet still names them on its sources
        return self.status.get("vaults") or [
            {"name": _name, "kind": "", "filesystem": "", "region": ""}
            for _name in dict.fromkeys(_s["vault"] for _s in self.sources)
        ]

    @property
    def sources(self) -> list[dict[str, Any]]:
        return self.status.get("sources", [])

    @property
    def tasks(self) -> list[dict[str, Any]]:
        return self.status.get("tasks", [])


class Fleet:
    """
    Every node the primary one speaks for, looked at every `refresh_seconds` and remembered on disk.

    A node that stops answering keeps its last status and datasets, so they can still be searched, and is logged
    once when it goes and once when it is back.

    Args:
    ----------
        peers (list[BasePeer]):
            The nodes, this one first.
        directory (Path):
            Where the last answers are kept.
        logger (logging.Logger):
            Where outages are reported.
        refresh_seconds (float):
            Time between two looks.
        first_look_seconds (float):
            How long a request waits for a node that was never looked at.

    Methods:
    ----------
        start() -> None / stop() -> None:
            Start looking, stop and close the peers.
        refresh(name) -> NodeView:
            Look at a node now.
        view(name) -> NodeView / views() -> list[NodeView]:
            What is known, a node never looked at is looked at first.
        peer(name) -> BasePeer:
            The node itself, NodeBadRequestError when there is no such node.
        remember(name, dataset, detail) -> None:
            Keep the detail of a dataset for when the node is away.

    """

    # ---------- Class variables ----------
    _reasons: ClassVar[dict[type[Exception], str]] = {
        PeerUnauthorizedError: "refused the credentials",
        PeerOutdatedError: "runs an older version, upgrade it",
    }

    # ---------- Instance variables ----------
    directory: Path
    logger: logging.Logger
    refresh_seconds: float
    first_look_seconds: float
    _peers: dict[str, BasePeer]
    _views: dict[str, NodeView]
    _looking: dict[str, Future]
    _lock: threading.RLock
    _pool: ThreadPoolExecutor
    _stop_event: threading.Event
    _worker: threading.Thread | None

    def __init__(
        self,
        peers: list[BasePeer],
        directory: Path,
        logger: logging.Logger,
        refresh_seconds: float = 60,
        first_look_seconds: float = 10,
    ) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(
            parents=True,
            exist_ok=True,
        )
        self.logger = logger
        self.refresh_seconds = refresh_seconds
        self.first_look_seconds = first_look_seconds
        self._peers = {_p.name: _p for _p in peers}
        self._views = {_p.name: self._load(_p) for _p in peers}
        self._looking = {}
        self._lock = threading.RLock()
        self._pool = ThreadPoolExecutor(
            max_workers=max(4, 2 * len(peers)),
            thread_name_prefix="fleet",
        )
        self._stop_event = threading.Event()
        self._worker = None

    # ---------- Properties ----------
    @property
    def names(self) -> list[str]:
        return list(self._peers)

    # ---------- Public methods ----------
    def start(self) -> None:
        self._stop_event = threading.Event()
        self._worker = threading.Thread(
            target=self._loop,
            args=(self._stop_event,),
            name="fleet-probe",
            daemon=True,
        )
        self._worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None
        self._pool.shutdown(wait=False, cancel_futures=True)
        for _peer in self._peers.values():
            _peer.close()

    def peer(
        self,
        name: str,
    ) -> BasePeer:
        _peer: BasePeer | None = self._peers.get(name)
        if _peer is None:
            raise NodeBadRequestError(f"unknown node {name!r}, one of {', '.join(self._peers)}")
        return _peer

    def refresh(
        self,
        name: str,
    ) -> NodeView:
        self._look_later(name).result()
        return self._views[name]

    def view(
        self,
        name: str,
    ) -> NodeView:
        self.peer(name)
        self._first_look([name])
        return self._views[name]

    def views(self) -> list[NodeView]:
        self._first_look(self.names)
        return [self._views[_n] for _n in self.names]

    def remember(
        self,
        name: str,
        dataset: str,
        detail: dict[str, Any],
    ) -> None:
        with self._lock:
            self._views[name].details[dataset] = detail
            self._save(self._views[name])

    # ---------- Private methods ----------
    def _first_look(
        self,
        names: list[str],
    ) -> None:
        # Only a node never looked at is waited for, one that is down does not slow every request
        _futures: list[Future] = [self._look_later(_n) for _n in names if not self._views[_n].checked]
        if _futures:
            wait(_futures, timeout=self.first_look_seconds)

    def _look_later(
        self,
        name: str,
    ) -> Future:
        # One look at a time per node, a slow one is not piled up on
        with self._lock:
            _running: Future | None = self._looking.get(name)
            if _running is None or _running.done():
                _running = self._pool.submit(self._look, name)
                self._looking[name] = _running
            return _running

    def _look(
        self,
        name: str,
    ) -> None:
        _peer: BasePeer = self._peers[name]
        _before: NodeView = self._views[name]
        try:
            _status: dict[str, Any] = _peer.status()
            _datasets: list[dict[str, Any]] = _peer.datasets()
            if not self._current(_datasets):
                raise PeerOutdatedError(f"node {name} does not name the vaults of its datasets")
        except Exception as e:
            _reason: str = self._reasons.get(type(e), "did not answer")
            if _before.reachable or not _before.checked:
                self.logger.warning(f"node {name} {_reason}: {type(e).__name__}")
            with self._lock:
                _before.reachable = False
                _before.error = _reason
            return
        if not _before.reachable and _before.checked:
            self.logger.info(f"node {name} is back")
        with self._lock:
            _before.reachable = True
            _before.error = ""
            _before.status = _status
            _before.datasets = _datasets
            _before.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self._save(_before)

    def _loop(
        self,
        stop: threading.Event,
    ) -> None:
        _delay: float = 0
        while not stop.wait(_delay):
            for _name in self.names:
                self._look_later(_name)
            _delay = self.refresh_seconds

    @staticmethod
    def _current(
        datasets: list[dict[str, Any]],
    ) -> bool:
        return all("vault" in _d for _d in datasets)

    def _path(
        self,
        name: str,
    ) -> Path:
        return self.directory / f"{name}.json"

    def _load(
        self,
        peer: BasePeer,
    ) -> NodeView:
        _view: NodeView = NodeView(
            name=peer.name,
            description=peer.description,
            endpoint=peer.endpoint,
        )
        try:
            _kept: dict[str, Any] = json.loads(self._path(peer.name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _view
        if not self._current(_kept.get("datasets", [])):
            return _view
        _view.updated_at = _kept.get("updated_at")
        _view.status = _kept.get("status", {})
        _view.datasets = _kept.get("datasets", [])
        _view.details = _kept.get("details", {})
        return _view

    def _save(
        self,
        view: NodeView,
    ) -> None:
        _temp: Path = self._path(view.name).with_suffix(".tmp")
        try:
            _temp.write_text(
                json.dumps(
                    {
                        "updated_at": view.updated_at,
                        "status": view.status,
                        "datasets": view.datasets,
                        "details": view.details,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            _temp.replace(self._path(view.name))
        except OSError as e:
            self.logger.warning(f"node cache not saved: {type(e).__name__}")
