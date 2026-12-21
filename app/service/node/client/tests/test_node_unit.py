from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import polars as pl
import pytest

from app.internal.logstream import LogStream
from app.protocol.run.run import Run
from app.service.node.client.node import NodeClient
from app.service.node.dra import DRABusyError, DRADataResult, DRAQueryError, DRARejectedError
from app.service.node.service.errors import (
    NodeBadRequestError,
    NodeDatasetNotFoundError,
    NodeRunNotFoundError,
    NodeSourceNotFoundError,
)

from .conftest import write_dataset_run


class TestNodeClientIsAbstract:
    def test_cannot_be_instantiated(self):
        with pytest.raises(TypeError):
            NodeClient()


class TestContract:
    """Every implementation answers the same, so these run on the local and the http client."""

    def test_is_a_node_client(self, client):
        assert isinstance(client, NodeClient)

    def test_context_manager_returns_the_client(self, client):
        with client as _inner:
            assert _inner is client

    def test_list_sources(self, client):
        _res = client.list_sources()
        assert [s["name"] for s in _res] == ["src"]
        assert sorted(_res[0]["datasets"]) == ["alpha", "beta"]

    def test_get_source(self, client):
        assert client.get_source("src")["name"] == "src"

    def test_get_unknown_source_raises(self, client):
        with pytest.raises(NodeSourceNotFoundError):
            client.get_source("nope")

    def test_list_logs(self, client, vault, tmp_path):
        # Give the source a real stream that writes a file
        _stream = LogStream(name="src", file_path=tmp_path / "logs", console_verbose=False)
        object.__setattr__(vault.source("src"), "log_stream", _stream)
        _stream.info("first")
        _stream.info("second")
        assert [e["msg"] for e in client.list_logs("src")] == ["second", "first"]
        assert [e["msg"] for e in client.list_logs("src", limit=1)] == ["second"]

    def test_list_logs_of_unknown_source_raises(self, client):
        with pytest.raises(NodeSourceNotFoundError):
            client.list_logs("nope")

    def test_list_logs_rejects_non_positive_limit(self, client):
        with pytest.raises(NodeBadRequestError):
            client.list_logs("src", limit=0)

    def test_list_node_logs(self, client, log):
        log.read.return_value = [{"msg": "second"}, {"msg": "first"}]
        assert [e["msg"] for e in client.list_node_logs()] == ["second", "first"]
        log.read.assert_called_with(limit=None)
        client.list_node_logs(limit=1)
        log.read.assert_called_with(limit=1)

    def test_list_node_logs_rejects_non_positive_limit(self, client):
        with pytest.raises(NodeBadRequestError):
            client.list_node_logs(limit=0)

    def test_list_system_logs(self, client, service):
        service._system_log = MagicMock(spec=LogStream)
        service._system_log.read.return_value = [{"msg": "second"}, {"msg": "first"}]
        assert [e["msg"] for e in client.list_system_logs()] == ["second", "first"]
        client.list_system_logs(limit=1)
        service._system_log.read.assert_called_with(limit=1)

    def test_list_system_logs_without_a_system_log_is_empty(self, client):
        assert client.list_system_logs() == []

    def test_list_system_logs_rejects_non_positive_limit(self, client):
        with pytest.raises(NodeBadRequestError):
            client.list_system_logs(limit=0)

    def test_list_datasets_of_all_and_one_source(self, client):
        assert sorted(d["dataset"] for d in client.list_datasets()) == ["src.alpha", "src.beta"]
        assert sorted(d["name"] for d in client.list_datasets("src")) == ["alpha", "beta"]

    def test_list_datasets_of_unknown_source_raises(self, client):
        with pytest.raises(NodeSourceNotFoundError):
            client.list_datasets("nope")

    def test_get_dataset(self, client):
        _res = client.get_dataset("src", "beta")
        assert _res["dataset"] == "src.beta"
        assert _res["partitions"] == ["year"]

    def test_get_unknown_dataset_raises(self, client):
        with pytest.raises(NodeDatasetNotFoundError):
            client.get_dataset("src", "nope")

    def test_list_assetfiles(self, client, vault):
        write_dataset_run(vault, "beta", pl.DataFrame({"a": [1, 1], "year": ["2023", "2024"]}))
        _res = client.list_assetfiles("src", "beta")
        assert sorted(f["partitions"]["year"] for f in _res) == ["2023", "2024"]

    def test_list_assetfiles_of_unknown_dataset_raises(self, client):
        with pytest.raises(NodeDatasetNotFoundError):
            client.list_assetfiles("src", "nope")

    def test_list_assetfiles_window(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1]}))
        _modified = client.list_assetfiles("src", "alpha")[0]["modified_at"]
        assert len(client.list_assetfiles("src", "alpha", since=_modified - 10)) == 1
        assert len(client.list_assetfiles("src", "alpha", since=_modified + 10)) == 0
        assert len(client.list_assetfiles("src", "alpha", until=_modified - 10)) == 0

    def test_list_assetfiles_window_accepts_datetimes(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1]}))
        _now = datetime.now(timezone.utc)
        assert len(client.list_assetfiles("src", "alpha", since=_now - timedelta(days=1))) == 1
        assert len(client.list_assetfiles("src", "alpha", since=_now + timedelta(days=1))) == 0

    def test_list_qualities(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1, 2, 3]}))
        _res = client.list_qualities("src", "alpha")
        assert _res[0]["quality"]["height"] == 3

    def test_page_methods(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1, 2, 3]}))
        assert client.page_assetfiles("src", "alpha", limit=10)["total"] == 1
        _res = client.page_qualities("src", "alpha", limit=10)
        assert _res["items"][0]["quality"]["height"] == 3

    def test_list_definitions(self, client, vault):
        write_dataset_run(
            vault, "beta", pl.DataFrame({"a": [1], "year": ["2022"]}), Run(run_id="20240101T000000Z-00000001")
        )
        write_dataset_run(
            vault, "beta", pl.DataFrame({"a": [1], "year": ["2023"]}), Run(run_id="20240102T000000Z-00000002")
        )
        write_dataset_run(
            vault, "beta", pl.DataFrame({"a": [1], "b": [2], "year": ["2024"]}), Run(run_id="20240103T000000Z-00000003")
        )
        _res = client.list_definitions("src", "beta")
        assert [len(g["columns"]) for g in _res] == [2, 3]
        assert sorted(p["year"] for p in _res[0]["partitions"]) == ["2022", "2023"]
        assert [p["year"] for p in _res[1]["partitions"]] == ["2024"]

    def test_list_runs(self, client, vault):
        vault.dataset("src", "alpha").run()
        _res = client.list_runs("src", "alpha")
        assert len(_res) == 1
        assert _res[0]["status"] == "success"
        assert _res[0]["owner"] == "centre"

    def test_list_runs_filters(self, client, vault):
        _dataset = vault.dataset("src", "alpha")
        _dataset.run(run=Run(run_id="20240101T000000Z-00000001"))
        _dataset.run(run=Run(run_id="20240102T000000Z-00000002"))
        assert len(client.list_runs("src", "alpha", limit=1)) == 1
        assert client.list_runs("src", "alpha", status="failed") == []

    def test_list_runs_of_unknown_dataset_raises(self, client):
        with pytest.raises(NodeDatasetNotFoundError):
            client.list_runs("src", "nope")

    def test_list_runs_with_a_bad_status_raises(self, client):
        with pytest.raises(NodeBadRequestError):
            client.list_runs("src", "alpha", status="nope")

    def test_submit_dataset_run_and_get_it_back(self, client):
        _run = client.submit_dataset_run("src", "alpha", {"date": "2024-01-01"})
        assert _run["status"] == "running"
        for _ in range(200):
            _res = client.get_dataset_run("src", "alpha", _run["id"])
            if _res["status"] != "running":
                break
            time.sleep(0.05)
        assert _res["id"] == _run["id"]
        assert _res["status"] == "success"
        assert _res["events"] == []
        assert [r["id"] for r in client.list_runs("src", "alpha")] == [_run["id"]]

    def test_submit_dataset_run_without_params(self, client):
        assert client.submit_dataset_run("src", "alpha")["status"] == "running"

    def test_submit_dataset_run_of_unknown_dataset_raises(self, client):
        with pytest.raises(NodeDatasetNotFoundError):
            client.submit_dataset_run("src", "nope")

    def test_get_unknown_dataset_run_raises(self, client):
        with pytest.raises(NodeRunNotFoundError):
            client.get_dataset_run("src", "alpha", "20240101T000000Z-00000000")

    def test_get_dataset_run_of_unknown_dataset_raises(self, client):
        with pytest.raises(NodeDatasetNotFoundError):
            client.get_dataset_run("src", "nope", "x")

    def test_query(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1, 2, 3]}))
        _res = client.query("SELECT max(a) AS top FROM src.alpha")
        assert isinstance(_res, DRADataResult)
        assert _res.columns == ["top"]
        assert _res.rows == [[3]]
        assert _res.truncated is False

    def test_sum_of_integers_is_a_number(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1, 2, 3]}))
        _res = client.query("SELECT sum(a) AS total FROM src.alpha")
        assert _res.rows == [[6]]
        assert type(_res.rows[0][0]) is int

    def test_query_with_partitions(self, client, vault):
        write_dataset_run(vault, "beta", pl.DataFrame({"a": [1, 5], "year": ["2023", "2024"]}))
        _res = client.query("SELECT max(a) FROM src.beta WHERE year = '2024'")
        assert _res.rows == [[5]]

    def test_rejected_query_raises(self, client):
        with pytest.raises(DRARejectedError):
            client.query("DROP TABLE x")

    def test_failed_query_raises(self, client, vault):
        write_dataset_run(vault, "alpha", pl.DataFrame({"a": [1]}))
        with pytest.raises(DRAQueryError):
            client.query("SELECT nope FROM src.alpha")

    def test_blank_query_raises(self, client):
        with pytest.raises((NodeBadRequestError, DRARejectedError)):
            client.query("   ")

    def test_busy_node_raises(self, client, service, monkeypatch):
        def _busy(caller, sql):
            raise DRABusyError("every session is busy")

        monkeypatch.setattr(service, "query", _busy)
        with pytest.raises(DRABusyError, match="every session is busy"):
            client.query("SELECT 1")

    def test_health(self, client):
        _res = client.health()
        assert _res["kind"] == "node"
        assert _res["is_running"] is True

    def test_list_machine_snapshots(self, client, service):
        service._machine._record()
        _res = client.list_machine_snapshots()
        assert len(_res) == 1
        assert _res[0]["mem_total_mb"] > 0

    def test_list_machine_snapshots_window(self, client, service):
        service._machine._record()
        assert len(client.list_machine_snapshots(hours=1)) == 1
        assert len(client.list_machine_snapshots(hours=0.0001)) in (0, 1)

    def test_list_machine_snapshots_rejects_non_positive_hours(self, client):
        with pytest.raises(NodeBadRequestError):
            client.list_machine_snapshots(hours=0)
