from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from fortress_app.dra import DRABusyError, DRADataResult
from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.query.query_spool import QuerySpool


@dataclass
class _Query:
    owner: str
    done: threading.Event = field(default_factory=threading.Event)
    error: Exception | None = None
    finished_at: float = 0.0
    columns: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    truncated_by: str | None = None
    elapsed_ms: float = 0.0
    offsets: list[int] = field(default_factory=lambda: [0])

    @property
    def size(self) -> int:
        return self.offsets[-1]


class QueryHub:
    """
    Run each statement once and page through its stored result.

    A statement still running after `wait_seconds` is answered with its id to ask again, the same id pages the
    result. A result is kept `ttl_seconds` and only its owner can read it, the oldest results are dropped when the
    spool grows over `spool_max_mb`.

    Args:
    ----------
        execute (Callable[[str, str], DRADataResult]):
            Runs a statement for a caller.
        spool (QuerySpool):
            Where results are stored.
        wait_seconds (float):
            How long a request waits for a running query.
        ttl_seconds (float):
            How long a finished result is kept.
        spool_max_mb (float):
            Total size of the stored results.
        max_inflight (int):
            Queries running at once, more get DRABusyError.
        clock (Callable[[], float]):
            Monotonic seconds, replaceable for tests.
        logger (logging.Logger | None):
            Where refusals go, default is the `fortress.dra` logger.

    Methods:
    ----------
        submit(caller, sql, page_rows=500) -> dict:
            Run a statement, the first page or `{"state": "running"}`.
        fetch(caller, query_id, cursor=0, page_rows=500) -> dict:
            A page of a statement, waits while it runs.

    """

    # ---------- Class variables ----------
    default_page_rows: ClassVar[int] = 500
    max_page_rows: ClassVar[int] = 1000

    # ---------- Instance variables ----------
    spool: QuerySpool
    wait_seconds: float
    ttl_seconds: float
    spool_max_bytes: int
    max_inflight: int
    _execute: Callable[[str, str], DRADataResult]
    _clock: Callable[[], float]
    _logger: logging.Logger
    _queries: dict[str, _Query]
    _lock: threading.Lock

    def __init__(
        self,
        execute: Callable[[str, str], DRADataResult],
        spool: QuerySpool,
        wait_seconds: float = 40,
        ttl_seconds: float = 600,
        spool_max_mb: float = 512,
        max_inflight: int = 4,
        clock: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self.spool = spool
        self.wait_seconds = wait_seconds
        self.ttl_seconds = ttl_seconds
        self.spool_max_bytes = int(spool_max_mb * 1024 * 1024)
        self.max_inflight = max_inflight
        self._execute = execute
        self._clock = clock
        self._logger = logger or logging.getLogger("fortress.dra")
        self._queries = {}
        self._lock = threading.Lock()

    # ---------- Public methods ----------
    def submit(
        self,
        caller: str,
        sql: str,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        _page_rows: int = self._check_page(page_rows)
        _query_id: str = uuid.uuid4().hex
        with self._lock:
            self._expire()
            if sum(1 for _q in self._queries.values() if not _q.done.is_set()) >= self.max_inflight:
                self._logger.warning(
                    f"dra busy: {caller}",
                    extra={"metadata": {"max_inflight": self.max_inflight, "sql": sql[:500]}},
                )
                raise DRABusyError(f"{self.max_inflight} queries are already running")
            _query: _Query = _Query(owner=caller)
            self._queries[_query_id] = _query

        threading.Thread(
            target=self._run,
            args=(_query_id, _query, sql),
            name=f"query-{_query_id[:8]}",
            daemon=True,
        ).start()
        return self._page(_query_id, _query, 0, _page_rows)

    def fetch(
        self,
        caller: str,
        query_id: str,
        cursor: int = 0,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        _page_rows: int = self._check_page(page_rows)
        if cursor < 0:
            raise NodeBadRequestError("cursor must not be negative")
        with self._lock:
            self._expire()
            _query: _Query | None = self._queries.get(query_id)
        # Another caller learns nothing about it, not even that it exists
        if _query is None or _query.owner != caller:
            raise NodeNotFoundError("no such query, results are kept for a limited time")
        return self._page(query_id, _query, cursor, _page_rows)

    # ---------- Private methods ----------
    def _check_page(
        self,
        page_rows: int | None,
    ) -> int:
        _rows: int = self.default_page_rows if page_rows is None else page_rows
        if not 1 <= _rows <= self.max_page_rows:
            raise NodeBadRequestError(f"page_rows must be between 1 and {self.max_page_rows}")
        return _rows

    def _run(
        self,
        query_id: str,
        query: _Query,
        sql: str,
    ) -> None:
        try:
            _result: DRADataResult = self._execute(query.owner, sql)
            query.offsets = self.spool.write(query_id, _result.rows)
            query.columns = _result.columns
            query.types = _result.types
            query.truncated_by = _result.truncated_by
            query.elapsed_ms = _result.elapsed_ms
        except Exception as e:
            query.error = e
        finally:
            query.finished_at = self._clock()
            query.done.set()
            with self._lock:
                self._evict(keep=query_id)

    def _page(
        self,
        query_id: str,
        query: _Query,
        cursor: int,
        page_rows: int,
    ) -> dict[str, Any]:
        if not query.done.wait(self.wait_seconds):
            return {"query_id": query_id, "state": "running"}
        if query.error is not None:
            raise query.error
        try:
            _rows: list = self.spool.read(query_id, query.offsets, cursor, page_rows)
        except FileNotFoundError:
            raise NodeNotFoundError("the result was dropped to make room, run the query again") from None
        _total: int = len(query.offsets) - 1
        _next: int = cursor + len(_rows)
        return {
            "query_id": query_id,
            "state": "done",
            "columns": query.columns,
            "types": query.types,
            "rows": _rows,
            "total_rows": _total,
            "truncated_by": query.truncated_by,
            "elapsed_ms": query.elapsed_ms,
            "next_cursor": _next if _next < _total else None,
        }

    def _expire(self) -> None:
        _now: float = self._clock()
        for _query_id, _query in list(self._queries.items()):
            if _query.done.is_set() and _now - _query.finished_at >= self.ttl_seconds:
                self._drop(_query_id)

    def _evict(
        self,
        keep: str,
    ) -> None:
        _done: list[tuple[float, str]] = sorted(
            (_q.finished_at, _i) for _i, _q in self._queries.items() if _q.done.is_set() and _i != keep
        )
        _total: int = sum(_q.size for _q in self._queries.values() if _q.done.is_set())
        for _, _query_id in _done:
            if _total <= self.spool_max_bytes:
                return
            _total -= self._queries[_query_id].size
            self._drop(_query_id)

    def _drop(
        self,
        query_id: str,
    ) -> None:
        self._queries.pop(query_id, None)
        self.spool.remove(query_id)
