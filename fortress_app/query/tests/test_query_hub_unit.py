from __future__ import annotations

import threading
from pathlib import Path

import pytest

from fortress_app.dra import DRABusyError, DRADataResult
from fortress_app.errors import NodeNotFoundError
from fortress_app.query import QueryHub, QuerySpool


def _result(
    rows: int,
) -> DRADataResult:
    return DRADataResult(
        columns=["n"],
        types=["BIGINT"],
        rows=[[_i] for _i in range(rows)],
    )


class TestQueryHub:
    def test_a_slow_query_answers_its_id_and_is_fetched_later(
        self,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ):
        _release: threading.Event = threading.Event()

        def _execute(caller: str, sql: str) -> DRADataResult:
            _release.wait(5)
            return _result(3)

        _hub: QueryHub = QueryHub(
            _execute,
            QuerySpool(tmp_path),
            wait_seconds=0.05,
            max_inflight=1,
        )
        _first: dict = _hub.submit("alice", "select 1")
        assert _first["state"] == "running"
        with pytest.raises(DRABusyError):
            _hub.submit("bob", "select 1")
        assert [_r.getMessage() for _r in caplog.records] == ["dra busy: bob"]

        _release.set()
        _hub.wait_seconds = 5
        _page: dict = _hub.fetch("alice", _first["query_id"])
        assert (_page["state"], _page["rows"]) == ("done", [[0], [1], [2]])

    def test_results_expire_and_the_oldest_make_room(
        self,
        tmp_path: Path,
    ):
        _now: list[float] = [0.0]
        _hub: QueryHub = QueryHub(
            lambda caller, sql: _result(200),
            QuerySpool(tmp_path),
            ttl_seconds=10,
            spool_max_mb=0.001,
            clock=lambda: _now[0],
        )
        _old: str = _hub.submit("alice", "a")["query_id"]
        _now[0] = 1.0
        _new: str = _hub.submit("alice", "b")["query_id"]
        with pytest.raises(NodeNotFoundError):
            _hub.fetch("alice", _old)
        assert _hub.fetch("alice", _new)["total_rows"] == 200

        _now[0] = 20.0
        with pytest.raises(NodeNotFoundError):
            _hub.fetch("alice", _new)
        assert list(tmp_path.iterdir()) == []
