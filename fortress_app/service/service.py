from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, ClassVar

from fortress_app.catalog import NodeCatalog
from fortress_app.dra import (
    DRADataResult,
    DRAError,
    DRALimits,
    DRAPool,
    DRAQueryError,
    DRARefreshError,
    DRARejectedError,
    DRASession,
)
from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.log import NodeLog
from fortress_app.machine import MachineMonitor
from fortress_app.mirror import MirrorBoard
from fortress_app.query import QueryHub, QuerySpool
from fortress_app.setting import NodeSetting, QuerySetting
from fortress_app.task import BaseTaskProbe, TaskBoard, TaskProbeFactory


class NodeService:
    """
    A read-only node: what its vaults hold, how the scheduled tasks went, SQL over the compact data.

    It never triggers a task, collection runs on the scheduled compute whether the node is up or not. The only
    vaults it writes are its mirrors, besides its own `work_dir`: logs, result pages, machine snapshots.

    Args:
    ----------
        setting (NodeSetting):
            The node.
        probe (BaseTaskProbe | None):
            Compute platform of the tasks, built from `setting.tasks` when omitted.

    Attributes:
    ----------
        log (NodeLog):
            The node log.
        catalog (NodeCatalog):
            The vaults.
        mirrors (MirrorBoard):
            The mirror vaults and their syncs.

    Methods:
    ----------
        start() -> None / stop() -> None:
            Start and stop sampling the machine, stop closes the query sessions.
        status() -> dict:
            Sources and tasks, what needs looking at.
        datasets(source=None) / dataset(vault, source, dataset) -> list[dict] / dict:
            See `NodeCatalog`.
        runs(vault, source, dataset, status=None, limit=20) / run(vault, source, dataset, run_id):
            See `NodeCatalog`.
        submit_query(caller, sql, page_rows=None) / fetch_query(caller, query_id, cursor=0, page_rows=None) -> dict:
            See `QueryHub`, each caller has its own query session and results.
        task_logs(function, since=None, until=None, limit=200) -> list[dict]:
            Log lines of a task function.
        logs(limit=200) -> list[dict]:
            Node log, newest first.
        machine_snapshots(hours=None) -> list[dict]:
            Host machine over time.

    """

    # ---------- Class variables ----------
    _refresh_seconds: ClassVar[float] = 120.0

    # ---------- Instance variables ----------
    setting: NodeSetting
    log: NodeLog
    catalog: NodeCatalog
    mirrors: MirrorBoard
    _machine: MachineMonitor
    _pool: DRAPool
    _hub: QueryHub
    _board: TaskBoard | None

    def __init__(
        self,
        setting: NodeSetting,
        probe: BaseTaskProbe | None = None,
    ) -> None:
        self.setting = setting
        self.log = NodeLog(
            setting.work_dir / "logs",
            setting.log_level,
        )
        self.catalog = NodeCatalog(
            setting.vaults,
            cache_seconds=setting.catalog_cache_seconds,
            logger=self.log.logger,
        )
        self.mirrors = MirrorBoard(
            node=setting.name,
            vaults=setting.vaults,
            work_dir=setting.work_dir / "mirror",
            logger=self.log.logger,
            on_synced=self.catalog.invalidate,
        )
        self.mirrors.check()
        self._machine = MachineMonitor(
            setting=setting.machine,
            path=setting.work_dir / "machine.jsonl",
            logger=self.log.logger,
        )
        _query: QuerySetting = setting.query
        self._pool = DRAPool(
            factory=self._build_session,
            max_sessions=_query.max_sessions,
            max_idle_seconds=_query.session_idle_seconds,
            logger=self.log.logger,
        )
        self._hub = QueryHub(
            execute=self._execute,
            spool=QuerySpool(setting.work_dir / "results"),
            wait_seconds=_query.wait_seconds,
            ttl_seconds=_query.result_ttl_seconds,
            spool_max_mb=_query.spool_max_mb,
            max_inflight=_query.max_inflight,
            logger=self.log.logger,
        )
        self._board = None
        if setting.tasks is not None:
            self._board = TaskBoard(
                setting=setting.tasks,
                probe=probe or TaskProbeFactory.load(setting.tasks),
                catalog=self.catalog,
                logger=self.log.logger,
            )

    # ---------- Public methods ----------
    def start(self) -> None:
        self._machine.start()
        self.mirrors.start()
        self.log.logger.info(f"node {self.setting.name} started")

    def stop(self) -> None:
        self._pool.reset()
        self.mirrors.stop()
        self._machine.stop()
        self.log.logger.info(f"node {self.setting.name} stopped")

    def health(self) -> dict[str, Any]:
        return {
            "name": self.setting.name,
            "status": "ok",
            **self._pool.stats(),
        }

    def status(self) -> dict[str, Any]:
        _sources: list[dict[str, Any]] = self.catalog.sources()
        _tasks: list[dict[str, Any]] = []
        _tasks_error: str | None = None
        if self._board is not None:
            try:
                _tasks = self._board.board()
            except Exception as e:
                # The data is still worth showing when the platform is unreachable
                self.log.logger.warning(f"task board failed: {type(e).__name__}")
                _tasks_error = type(e).__name__
        return {
            "node": self.setting.name,
            "regions": sorted({_v.region or _v.filesystem for _v in self.setting.vaults}),
            "vaults": [
                {"name": _v.name, "kind": _v.kind, "filesystem": _v.filesystem, "region": _v.region or ""}
                for _v in self.setting.vaults
            ],
            "sources": _sources,
            "tasks": _tasks,
            "tasks_error": _tasks_error,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    def datasets(
        self,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.catalog.datasets(source)

    def dataset(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        return self.catalog.dataset(vault, source, dataset)

    def runs(
        self,
        vault: str,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        return self.catalog.runs(
            vault,
            source,
            dataset,
            status,
            limit,
        )

    def run(
        self,
        vault: str,
        source: str,
        dataset: str,
        run_id: str,
    ) -> dict[str, Any]:
        return self.catalog.run(
            vault,
            source,
            dataset,
            run_id,
        )

    def submit_query(
        self,
        caller: str,
        sql: str,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        if not isinstance(sql, str) or not sql.strip():
            raise NodeBadRequestError("sql must be one SELECT statement")
        return self._hub.submit(
            caller,
            sql,
            page_rows,
        )

    def fetch_query(
        self,
        caller: str,
        query_id: str,
        cursor: int = 0,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        return self._hub.fetch(
            caller,
            query_id,
            cursor,
            page_rows,
        )

    def task_logs(
        self,
        function: str,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        if self._board is None:
            raise NodeNotFoundError("this node has no scheduled tasks")
        return self._board.logs(
            function,
            since,
            until,
            limit,
        )

    def logs(
        self,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise NodeBadRequestError("limit must be between 1 and 1000")
        return self.log.tail(limit)

    def machine_snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]:
        # `not > 0` also rejects NaN
        if hours is not None and not hours > 0:
            raise NodeBadRequestError("hours must be greater than 0")
        return self._machine.snapshots(hours)

    # ---------- Private methods ----------
    def _execute(
        self,
        caller: str,
        sql: str,
    ) -> DRADataResult:
        _meta: dict[str, Any] = {"caller": caller, "sql": sql[:500]}
        _started: float = time.monotonic()
        try:
            _result: DRADataResult = self._query(
                caller,
                sql,
                _meta,
            )
        except Exception as e:
            _meta["error"] = type(e).__name__
            _meta["message"] = str(e)[:1000]
            _meta["duration_ms"] = round((time.monotonic() - _started) * 1000, 2)
            # A bad statement is the caller's to fix, anything else is worth a look
            self.log.logger.log(
                logging.INFO if isinstance(e, (DRARejectedError, DRAQueryError)) else logging.WARNING,
                f"query failed: {caller}",
                extra={"metadata": _meta},
                # The traceback of what nothing here expects
                exc_info=not isinstance(e, (DRAError, NodeBadRequestError, NodeNotFoundError)),
            )
            raise
        _meta["rows"] = len(_result.rows)
        _meta["truncated_by"] = _result.truncated_by
        _meta["elapsed_ms"] = _result.elapsed_ms
        # Beyond `elapsed_ms` this covers mounting the snapshot and waiting for the session
        _meta["duration_ms"] = round((time.monotonic() - _started) * 1000, 2)
        self.log.logger.info(
            f"query ok: {caller}",
            extra={"metadata": _meta},
        )
        return _result

    def _query(
        self,
        caller: str,
        sql: str,
        meta: dict[str, Any],
    ) -> DRADataResult:
        _mounts = self.catalog.mounts(sql)
        _directories: list[str] = [_m.directory for _m in _mounts]
        meta["datasets"] = [_m.name for _m in _mounts]
        with self._pool.lease(caller) as _session:
            meta["session_id"] = _session.session_id
            if _session.covers(_directories):
                self._refresh(_session)
                return _session.query(sql, _mounts)

        # A dataset appeared after the session was built, its folders are fixed, so build a new one
        self._pool.discard(caller, reason="new directories")
        with self._pool.lease(caller) as _session:
            meta["session_id"] = _session.session_id
            return _session.query(sql, _mounts)

    def _build_session(self) -> DRASession:
        _query: QuerySetting = self.setting.query
        try:
            _secrets: dict[str, Any] = self.catalog.secrets()
        except Exception as e:
            # As in `_refresh`, only the type goes on
            raise DRARefreshError(f"cannot get credentials: {type(e).__name__}") from None
        return DRASession(
            directories=self.catalog.directories(),
            secrets=_secrets,
            limits=DRALimits(
                timeout_seconds=_query.timeout_seconds,
                max_rows=_query.max_rows,
                max_result_mb=_query.max_result_mb,
                memory_limit_mb=_query.memory_limit_mb,
                threads=_query.threads,
            ),
        )

    def _refresh(
        self,
        session: DRASession,
    ) -> None:
        if time.monotonic() - session.refreshed_at < self._refresh_seconds:
            return
        try:
            session.refresh(self.catalog.secrets())
        except DRAError:
            raise
        except Exception as e:
            # What a credential provider says may hold secrets, only the type goes on
            raise DRARefreshError(f"cannot refresh credentials: {type(e).__name__}") from None
