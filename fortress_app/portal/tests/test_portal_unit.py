from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from fortress_app.errors import NodeBadRequestError, PeerUnavailableError
from fortress_app.peer import BasePeer
from fortress_app.portal import Fleet, Portal


class StubPeer(BasePeer):
    """A node answering from memory, `down` makes it stop answering."""

    def __init__(
        self,
        name: str,
        datasets: list[str],
        tasks: list[dict[str, Any]] | None = None,
        failed: list[str] | None = None,
    ) -> None:
        super().__init__(name)
        self.down = False
        self._datasets = datasets
        self._tasks = tasks or []
        self._failed = failed or []

    def status(self) -> dict[str, Any]:
        self._check()
        return {
            "regions": ["r"],
            "sources": [{"vault": "v", "name": "src", "failed": self._failed}],
            "tasks": self._tasks,
            "tasks_error": None,
        }

    def datasets(self) -> list[dict[str, Any]]:
        self._check()
        return [{"vault": "v", "source": "src", "dataset": _d, "description": f"{_d} prices"} for _d in self._datasets]

    def dataset(self, vault, source, dataset):
        self._check()
        return {"source": source, "dataset": dataset, "columns": [{"name": "v"}]}

    def submit_query(self, caller, sql, page_rows=None):
        return {"query_id": "q1", "state": "done", "caller": caller, "node_name": self.name}

    def fetch_query(self, caller, query_id, cursor=0, page_rows=None):
        return {"query_id": query_id, "state": "done", "cursor": cursor, "node_name": self.name}

    def runs(self, *args, **kwargs):
        return []

    def run(self, *args, **kwargs):
        return {}

    def task_logs(self, *args, **kwargs):
        return []

    def logs(self, limit=200):
        return []

    def machine_snapshots(self, hours=None):
        return []

    def _check(self) -> None:
        if self.down:
            raise PeerUnavailableError(f"{self.name} down")


def _task(
    trigger: str,
    state: str,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "function": "fn",
        "trigger": trigger,
        "state": state,
        "attention": [],
        "vault": "v",
        "source": "src",
        **extra,
    }


def _portal(
    tmp_path: Path,
    *peers: BasePeer,
) -> Portal:
    return Portal(Fleet(list(peers), tmp_path / "fleet", logging.getLogger("test")))


class TestPortal:
    def test_a_node_that_does_not_list_its_vaults_has_those_of_its_sources(
        self,
        tmp_path: Path,
    ):
        (_node,) = _portal(tmp_path, StubPeer("a", ["x"])).list_nodes()
        assert [(_v["name"], _v["kind"]) for _v in _node["vaults"]] == [("v", "")]

    def test_today_lists_what_needs_a_person_and_when_tasks_run_next(
        self,
        tmp_path: Path,
    ):
        _node: StubPeer = StubPeer(
            "a",
            ["x"],
            tasks=[
                _task("good", "success", next_at="2026-01-02T01:00:00+10:00"),
                _task("bad", "dataset_failed", failed_datasets=["x"], next_at="2026-01-02T00:00:00+00:00"),
                _task("off", "disabled", next_at=None),
            ],
            failed=["x", "y"],
        )
        _today: dict = _portal(tmp_path, _node).today()

        assert [(_i["what"], _i["reasons"]) for _i in _today["attention"]] == [
            ("fn/bad", ["dataset_failed: x"]),
            # x is told by its task already, y only by its last run
            ("v.src.y", ["last run failed"]),
        ]
        assert [_t["trigger"] for _t in _today["tasks"]["failed"]] == ["bad"]
        assert [_t["trigger"] for _t in _today["tasks"]["succeeded"]] == ["good"]
        # Ordered by instant, not by text
        assert [_r["trigger"] for _r in _today["next_runs"]] == ["good", "bad"]
        assert datetime.fromisoformat(_today["generated_at"])

    def test_a_node_that_is_away_is_still_searched_from_disk(
        self,
        tmp_path: Path,
    ):
        _node: StubPeer = StubPeer("a", ["daily"])
        _first: Portal = _portal(tmp_path, _node)
        _first.describe_dataset("v.src.daily")
        _first.fleet.stop()

        _node.down = True
        _later: Portal = _portal(tmp_path, _node)
        _later.fleet.refresh("a")
        assert [_n["reachable"] for _n in _later.list_nodes()] == [False]
        _found: dict = _later.search_datasets("daily prices")
        assert ([_d["dataset"] for _d in _found["datasets"]], _found["unreachable"]) == (["v.src.daily"], ["a"])
        _detail: dict = _later.describe_dataset("v.src.daily")
        assert (_detail["stale"], _detail["columns"]) == (True, [{"name": "v"}])
        assert _later.today()["attention"][0]["reasons"] == ["node did not answer"]

    def test_query_goes_to_the_node_holding_the_data_and_pages_there(
        self,
        tmp_path: Path,
    ):
        _portal_: Portal = _portal(tmp_path, StubPeer("a", ["one", "both"]), StubPeer("b", ["two", "both"]))
        _first: dict = _portal_.query("alice", "select * from v.src.two")
        assert (_first["node"], _first["caller"]) == ("b", "alice")
        assert _portal_.query("alice", query_id="q1", cursor=5)["node"] == "b"

        with pytest.raises(NodeBadRequestError, match="pass node"):
            _portal_.query("alice", "select * from v.src.both")
        with pytest.raises(NodeBadRequestError, match="on nodes a, b"):
            _portal_.describe_dataset("v.src.both")
