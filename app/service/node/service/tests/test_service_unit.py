from __future__ import annotations

import json
import threading
import time
from unittest.mock import MagicMock

import polars as pl
import pytest

from app.internal.constant.servicestate import ServiceState
from app.internal.logstream import LogStream
from app.protocol.constant.constant import WriteMode
from app.protocol.run.run import Run
from app.protocol.run.run_status import RunStatus
from app.resource.source._common.tests.fakes.base import FakeDataset
from app.resource.vault.manifest import MANIFEST_LOCATION
from app.service._common.auth import Principal
from app.service.machine.service.service import MachineService
from app.service.node.dra import DRABusyError, DRADataResult, DRARefreshError, DRARejectedError, DRASession
from app.service.node.service.errors import (
    NodeBadRequestError,
    NodeBusyError,
    NodeDatasetNotFoundError,
    NodeRunNotFoundError,
    NodeSourceNotFoundError,
)
from app.service.node.service.service import NodeService
from app.service.node.tests.support import build_vault, write_dataset
from app.setting.service import MachineServiceSetting, NodeServiceSetting

_ALICE = Principal(name="alice")
_BOB = Principal(name="bob")
_SQL = "SELECT * FROM src.alpha"


@pytest.fixture
def log(monkeypatch):
    _log = MagicMock(spec=LogStream)
    monkeypatch.setattr(LogStream, "from_setting", classmethod(lambda cls, setting: _log))
    return _log


@pytest.fixture
def vault(tmp_path):
    return build_vault(tmp_path)


def _node(vault, setting=None, **kwargs):
    return NodeService(setting or NodeServiceSetting(manifest_interval_seconds=0), {vault.name: vault}, **kwargs)


@pytest.fixture
def service(log, vault):
    _service = _node(vault)
    _service.start()
    yield _service
    _service.stop()


def _write(vault, dataset, df, run=None):
    return write_dataset(vault, "src", dataset, df, run)


class TestLifecycle:
    def test_methods_require_a_running_service(self, log, vault):
        _service = _node(vault)
        with pytest.raises(RuntimeError, match="not running"):
            _service.list_sources()
        with pytest.raises(RuntimeError, match="not running"):
            _service.query(_ALICE, "SELECT 1")

    def test_health_reports_sessions(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        assert service.health()["sessions"] == 0
        service.query(_ALICE, _SQL)
        assert service.health()["sessions"] == 1

    def test_stop_closes_sessions(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        service.query(_ALICE, _SQL)
        service.stop()
        assert service.health()["sessions"] == 0

    def test_a_source_name_in_two_vaults_is_refused(self, log, tmp_path):
        _one = build_vault(tmp_path, name="one")
        _two = build_vault(tmp_path, name="two")
        with pytest.raises(ValueError, match="Source 'src' is in vaults 'one' and 'two'"):
            NodeService(NodeServiceSetting(), {"one": _one, "two": _two})

    def test_serves_the_sources_of_every_vault(self, log, tmp_path):
        _one = build_vault(tmp_path, name="one", source="src")
        _two = build_vault(tmp_path, name="two", source="other")
        _service = NodeService(NodeServiceSetting(manifest_interval_seconds=0), {"one": _one, "two": _two})
        _service.start()
        try:
            assert {_s["name"]: _s["vault"] for _s in _service.list_sources()} == {"src": "one", "other": "two"}
        finally:
            _service.stop()


class TestCatalog:
    def test_list_sources(self, service):
        _res = service.list_sources()
        assert [s["name"] for s in _res] == ["src"]
        assert _res[0]["vault"] == "v"
        assert sorted(_res[0]["datasets"]) == ["alpha", "beta"]

    def test_list_sources_hides_paths_and_log_wiring(self, service):
        _res = service.list_sources()[0]
        assert "provision_path" not in _res
        assert "log_stream" not in _res
        assert "storage" not in _res

    def test_get_source(self, service):
        assert service.get_source("src")["name"] == "src"

    def test_get_unknown_source_raises(self, service):
        with pytest.raises(NodeSourceNotFoundError):
            service.get_source("nope")

    def test_list_datasets_of_all_sources(self, service):
        _res = service.list_datasets()
        assert sorted(d["dataset"] for d in _res) == ["src.alpha", "src.beta"]

    def test_list_datasets_of_one_source(self, service):
        _res = service.list_datasets(source="src")
        assert sorted(d["name"] for d in _res) == ["alpha", "beta"]

    def test_list_datasets_of_unknown_source_raises(self, service):
        with pytest.raises(NodeSourceNotFoundError):
            service.list_datasets(source="nope")

    def test_get_dataset(self, service):
        _res = service.get_dataset("src", "beta")
        assert _res["dataset"] == "src.beta"
        assert _res["source"] == "src"
        assert _res["vault"] == "v"
        assert _res["partitions"] == ["year"]
        assert _res["write_mode"] == "overwrite"

    def test_get_dataset_unknown_source_raises(self, service):
        with pytest.raises(NodeSourceNotFoundError):
            service.get_dataset("nope", "alpha")

    @pytest.mark.parametrize("name", ["nope", "src.alpha", ""])
    def test_get_dataset_unknown_dataset_raises(self, service, name):
        with pytest.raises(NodeDatasetNotFoundError):
            service.get_dataset("src", name)


class TestAssetfiles:
    def test_lists_assetfiles_with_partitions(self, service, vault):
        _write(vault, "beta", pl.DataFrame({"a": [1, 2], "year": ["2023", "2024"]}))
        _res = service.list_assetfiles("src", "beta")
        assert sorted(p["partitions"]["year"] for p in _res) == ["2023", "2024"]

    def test_an_item_names_the_file_and_the_run_that_wrote_it(self, service, vault):
        _record = _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        _file = service.list_assetfiles("src", "alpha")[0]
        assert _file["name"] == f"{_record.run_id}.parquet"
        assert _file["run_id"] == _record.run_id
        assert _file["size"] > 0
        assert _file["modified_at"] == Run(run_id=_record.run_id).run_datetime.timestamp()
        assert _file["partitions"] == {}

    def test_the_window_follows_the_run_time(self, service, vault):
        _old = Run.new(Run(run_id="20240101T000000Z-00000000").run_datetime)
        _new = Run.new(Run(run_id="20250101T000000Z-00000000").run_datetime)
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2024"]}), _old)
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2025"]}), _new)
        _mid = Run(run_id="20240601T000000Z-00000000").run_datetime
        assert [f["run_id"] for f in service.list_assetfiles("src", "beta", since=_mid)] == [_new.run_id]
        assert [f["run_id"] for f in service.list_assetfiles("src", "beta", until=_mid.timestamp())] == [_old.run_id]

    def test_empty_dataset(self, service):
        assert service.list_assetfiles("src", "alpha") == []

    def test_unknown_dataset_raises(self, service):
        with pytest.raises(NodeDatasetNotFoundError):
            service.list_assetfiles("src", "nope")


class TestQualities:
    def test_returns_a_quality_report_per_file(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1, 2, 3], "b": [None, "x", "x"]}))
        _res = service.list_qualities("src", "alpha")
        assert len(_res) == 1
        _quality = _res[0]["quality"]
        assert (_quality["height"], _quality["width"]) == (3, 2)
        assert _quality["complete_rows"] == 2
        _cols = {c["name"]: c for c in _quality["columns"]}
        assert _cols["b"]["null_count"] == 1
        assert _cols["b"]["null_rate"] == pytest.approx(1 / 3)
        assert _cols["a"]["is_unique"] is True
        assert _cols["a"]["is_constant"] is False

    def test_flags_all_null_and_constant_columns(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"n": [None, None], "c": [7, 7]}, schema={"n": pl.Int64, "c": pl.Int64}))
        _cols = {c["name"]: c for c in service.list_qualities("src", "alpha")[0]["quality"]["columns"]}
        assert _cols["n"]["is_all_null"] is True
        assert _cols["c"]["is_constant"] is True and _cols["c"]["is_all_null"] is False

    def test_a_file_without_health_has_no_quality(self, service, vault):
        _record = _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        _file = service.list_assetfiles("src", "alpha")[0]
        vault.storage.delete(_file["location"].replace("/partitions/", "/health/").removesuffix(".parquet") + ".json")
        assert service.list_qualities("src", "alpha")[0]["quality"] is None
        assert _record.run_id == service.list_qualities("src", "alpha")[0]["assetfile"]["run_id"]


class TestPages:
    @staticmethod
    def _three_years(vault):
        for _year in ("2022", "2023", "2024"):
            _run = Run(run_id=f"{_year}0101T000000Z-00000000")
            _write(vault, "beta", pl.DataFrame({"a": [1], "year": [_year]}), _run)

    def test_a_page_is_newest_first_with_the_total(self, service, vault):
        self._three_years(vault)
        _res = service.page_assetfiles("src", "beta", limit=2)
        assert _res["total"] == 3
        assert [f["partitions"]["year"] for f in _res["items"]] == ["2024", "2023"]

    def test_offset_moves_the_page(self, service, vault):
        self._three_years(vault)
        _res = service.page_assetfiles("src", "beta", limit=2, offset=2)
        assert [f["partitions"]["year"] for f in _res["items"]] == ["2022"]
        assert service.page_assetfiles("src", "beta", limit=2, offset=9)["items"] == []

    @pytest.mark.parametrize("limit, offset", [(0, 0), (-1, 0), (1, -1)])
    def test_bad_bounds_are_refused(self, service, limit, offset):
        with pytest.raises(NodeBadRequestError):
            service.page_assetfiles("src", "alpha", limit=limit, offset=offset)

    def test_unknown_dataset_raises(self, service):
        with pytest.raises(NodeDatasetNotFoundError):
            service.page_qualities("src", "nope", limit=1)

    def test_quality_page_matches_the_list(self, service, vault):
        self._three_years(vault)
        _res = service.page_qualities("src", "beta", limit=2, offset=1)
        assert _res["total"] == 3
        assert [r["assetfile"]["partitions"]["year"] for r in _res["items"]] == ["2023", "2022"]
        assert all(r["quality"]["height"] == 1 for r in _res["items"])

    def test_quality_page_reads_the_health_of_the_page_only(self, service, vault, monkeypatch):
        from app.protocol.asset.asset_read import AssetRead

        self._three_years(vault)
        _seen = []
        _read = AssetRead.read_health
        monkeypatch.setattr(AssetRead, "read_health", lambda self, loc: _seen.append(loc) or _read(self, loc))
        service.page_qualities("src", "beta", limit=1)
        assert len(_seen) == 1


class TestDefinitions:
    def test_a_version_lists_the_partitions_written_under_it(self, service, vault):
        _run = lambda day: Run(run_id=f"2024010{day}T000000Z-0000000{day}")  # noqa: E731
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2022"]}), _run(1))
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2023"]}), _run(2))
        _write(vault, "beta", pl.DataFrame({"a": [1], "b": [2], "year": ["2024"]}), _run(3))

        _res = service.list_definitions("src", "beta")
        # The partition column is a column of the definition
        assert [len(g["columns"]) for g in _res] == [2, 3]
        assert sorted(p["year"] for p in _res[0]["partitions"]) == ["2022", "2023"]
        assert [p["year"] for p in _res[1]["partitions"]] == ["2024"]
        assert [g["is_current"] for g in _res] == [False, True]
        assert all(len(g["fingerprint"]) == 64 for g in _res)

    def test_the_same_partition_is_listed_once(self, service, vault):
        _df = pl.DataFrame({"a": [1], "year": ["2022"]})
        _write(vault, "beta", _df, Run(run_id="20240101T000000Z-00000001"))
        _write(vault, "beta", _df, Run(run_id="20240102T000000Z-00000002"))
        _res = service.list_definitions("src", "beta")
        assert len(_res) == 1
        assert _res[0]["partitions"] == [{"year": "2022"}]

    def test_a_dataset_never_written_has_none(self, service):
        assert service.list_definitions("src", "beta") == []

    def test_a_run_of_the_same_second_that_sorts_first_belongs_to_the_first_version(self, service, vault):
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2022"]}), Run(run_id="20240101T000000Z-0000ffff"))
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2023"]}), Run(run_id="20240101T000000Z-00000001"))
        _res = service.list_definitions("src", "beta")
        assert len(_res) == 1
        assert sorted(p["year"] for p in _res[0]["partitions"]) == ["2022", "2023"]

    def test_columns_carry_the_description_and_unit_of_the_version(self, service, vault):
        _write(vault, "beta", pl.DataFrame({"a": [1], "b": [2], "c": [3], "year": ["2022"]}))
        _cols = {c["name"]: c for c in service.list_definitions("src", "beta")[0]["columns"]}
        assert (_cols["a"]["description"], _cols["a"]["unit"]) == ("First column", "kg")
        assert (_cols["b"]["description"], _cols["b"]["unit"]) == ("Second column", "")
        assert (_cols["c"]["description"], _cols["c"]["unit"]) == ("", "")


class TestRuns:
    def test_lists_the_runs_of_a_dataset(self, service, vault):
        vault.dataset("src", "alpha").run()
        _res = service.list_runs("src", "alpha")
        assert len(_res) == 1
        assert _res[0]["status"] == "success"
        assert _res[0]["owner"] == "centre"
        assert _res[0]["mode"] == "overwrite"
        assert _res[0]["assetfile_count"] == 1
        assert _res[0]["height"] == 3
        assert _res[0]["error"] is None
        assert _res[0]["finished_at"] >= _res[0]["started_at"]
        assert _res[0]["duration"] >= 0

    def test_does_not_expose_the_file_locations(self, service, vault):
        vault.dataset("src", "alpha").run()
        _res = service.list_runs("src", "alpha")
        assert "files" not in _res[0]
        assert "provider" not in _res[0]

    def test_dataset_without_runs_is_empty(self, service):
        assert service.list_runs("src", "alpha") == []

    def test_newest_first_and_limit_across_days(self, service, vault):
        _dataset = vault.dataset("src", "alpha")
        for _id in ("20240115T000000Z-00000001", "20240116T000000Z-00000002", "20240215T000000Z-00000003"):
            _dataset.run(run=Run(run_id=_id))
        _all = service.list_runs("src", "alpha")
        assert [r["id"] for r in _all] == [
            "20240215T000000Z-00000003",
            "20240116T000000Z-00000002",
            "20240115T000000Z-00000001",
        ]
        assert [r["id"] for r in service.list_runs("src", "alpha", limit=2)] == [r["id"] for r in _all[:2]]

    def test_status_filter(self, service, vault):
        _dataset = vault.dataset("src", "alpha")
        _dataset.run()
        _failed = Run.new()
        _writer = _dataset.asset_write()
        _writer.start_run(_failed, "centre", WriteMode.OVERWRITE)
        _writer.fail_run(_failed, "boom")
        assert [r["error"] for r in service.list_runs("src", "alpha", status="failed")] == ["boom"]
        assert len(service.list_runs("src", "alpha", status="success")) == 1
        assert service.list_runs("src", "alpha", status="running") == []

    def test_a_long_error_is_clipped(self, service, vault):
        _dataset = vault.dataset("src", "alpha")
        _run = Run.new()
        _writer = _dataset.asset_write()
        _writer.start_run(_run, "centre", WriteMode.OVERWRITE)
        _writer.fail_run(_run, "x" * 5000)
        assert len(service.list_runs("src", "alpha")[0]["error"]) == 500

    @pytest.mark.parametrize("status", ["done", "COMPLETED", "started", ""])
    def test_unknown_status_raises(self, service, status):
        with pytest.raises(NodeBadRequestError, match="status"):
            service.list_runs("src", "alpha", status=status)

    @pytest.mark.parametrize("limit", [0, -1])
    def test_limit_must_be_at_least_one(self, service, limit):
        with pytest.raises(NodeBadRequestError, match="limit"):
            service.list_runs("src", "alpha", limit=limit)

    def test_unknown_source_raises(self, service):
        with pytest.raises(NodeSourceNotFoundError):
            service.list_runs("nope", "alpha")

    def test_unknown_dataset_raises(self, service):
        with pytest.raises(NodeDatasetNotFoundError):
            service.list_runs("src", "nope")


class TestSubmitDatasetRun:
    @pytest.fixture
    def gate(self, service, monkeypatch):
        # Every dataset run blocks in fetch until the gate opens
        _gate = threading.Event()

        def _fetch(self, params=None):
            _gate.wait(10)
            return pl.DataFrame({"a": [1]})

        monkeypatch.setattr(FakeDataset, "fetch", _fetch)
        yield _gate
        _gate.set()

    @staticmethod
    def _wait(service, source, dataset, id):
        for _ in range(200):
            _res = service.get_dataset_run(source, dataset, id)
            if _res["status"] != "running":
                return _res
            time.sleep(0.05)
        raise AssertionError("run did not finish")

    def test_returns_a_running_record_at_once(self, service, gate):
        _res = service.submit_dataset_run("src", "alpha", {"k": "v"})
        assert _res["status"] == "running"
        assert service.get_dataset_run("src", "alpha", _res["id"])["status"] == "running"

    def test_run_completes_in_the_background(self, service, gate):
        _id = service.submit_dataset_run("src", "alpha")["id"]
        gate.set()
        _done = self._wait(service, "src", "alpha", _id)
        assert _done["status"] == "success"
        assert _done["assetfile_count"] == 1

    def test_run_is_owned_by_the_dataset_owner(self, service, vault, gate):
        _id = service.submit_dataset_run("src", "alpha")["id"]
        assert service.get_dataset_run("src", "alpha", _id)["owner"] == "centre"

    def test_a_failed_run_is_reported_failed(self, service, monkeypatch):
        def _boom(self, params=None):
            raise RuntimeError("boom")

        monkeypatch.setattr(FakeDataset, "fetch", _boom)
        _id = service.submit_dataset_run("src", "alpha")["id"]
        _done = self._wait(service, "src", "alpha", _id)
        assert _done["status"] == "failed"
        assert "boom" in _done["error"]

    def test_same_dataset_cannot_run_twice(self, service, gate):
        service.submit_dataset_run("src", "alpha")
        with pytest.raises(NodeBusyError, match="already running"):
            service.submit_dataset_run("src", "alpha")

    def test_dataset_can_run_again_once_finished(self, service, gate):
        _id = service.submit_dataset_run("src", "alpha")["id"]
        gate.set()
        self._wait(service, "src", "alpha", _id)
        # The slot is released after the record is final, give the worker a moment
        for _ in range(100):
            try:
                _second = service.submit_dataset_run("src", "alpha")
                break
            except NodeBusyError:
                time.sleep(0.02)
        else:
            raise AssertionError("slot was not released")
        assert _second["id"] != _id

    def test_source_limit_refuses_another_dataset(self, service, gate):
        service.submit_dataset_run("src", "alpha")
        with pytest.raises(NodeBusyError, match="Source 'src'"):
            service.submit_dataset_run("src", "beta")

    def test_source_limit_follows_max_threads(self, log, tmp_path, gate):
        _vault = build_vault(tmp_path, name="wide_vault", source="wide", max_threads=2)
        _service = NodeService(NodeServiceSetting(manifest_interval_seconds=0), {"w": _vault})
        _service.start()
        try:
            _service.submit_dataset_run("wide", "alpha")
            _service.submit_dataset_run("wide", "beta")
        finally:
            gate.set()
            _service.stop()

    def test_node_limit_refuses_another_source(self, log, tmp_path, gate):
        _vaults = {f"v{i}": build_vault(tmp_path, name=f"v{i}", source=f"s{i}") for i in range(3)}
        _service = NodeService(NodeServiceSetting(max_threads=2, manifest_interval_seconds=0), _vaults)
        _service.start()
        try:
            _service.submit_dataset_run("s0", "alpha")
            _service.submit_dataset_run("s1", "alpha")
            with pytest.raises(NodeBusyError, match="Node"):
                _service.submit_dataset_run("s2", "alpha")
        finally:
            gate.set()
            _service.stop()

    def test_a_refused_submit_writes_no_record(self, service, vault, gate):
        service.submit_dataset_run("src", "alpha")
        with pytest.raises(NodeBusyError):
            service.submit_dataset_run("src", "beta")
        assert service.list_runs("src", "beta") == []

    def test_params_must_be_an_object(self, service):
        with pytest.raises(NodeBadRequestError, match="params"):
            service.submit_dataset_run("src", "alpha", ["x"])

    def test_unknown_source_and_dataset_raise(self, service):
        with pytest.raises(NodeSourceNotFoundError):
            service.submit_dataset_run("nope", "alpha")
        with pytest.raises(NodeDatasetNotFoundError):
            service.submit_dataset_run("src", "nope")

    def test_requires_a_running_service(self, log, vault):
        with pytest.raises(RuntimeError, match="not running"):
            _node(vault).submit_dataset_run("src", "alpha")

    def test_stop_waits_for_the_runs_in_flight(self, log, vault, gate):
        _service = _node(vault)
        _service.start()
        _id = _service.submit_dataset_run("src", "alpha")["id"]
        threading.Timer(0.3, gate.set).start()
        _service.stop()
        assert vault.dataset("src", "alpha").asset_read().read_run(_id).status == RunStatus.SUCCESS


class TestGetDatasetRun:
    def test_returns_the_record_with_its_events(self, service, vault):
        _dataset = vault.dataset("src", "alpha")
        _record = _dataset.run()
        _res = service.get_dataset_run("src", "alpha", _record.run_id)
        assert (_res["id"], _res["status"]) == (_record.run_id, "success")
        assert _res["events"] == []

    def test_events_of_a_run_are_listed(self, service, vault):
        # A column that is null in every row is an event of the run
        _write(vault, "alpha", pl.DataFrame({"a": [1], "n": [None]}, schema={"a": pl.Int64, "n": pl.Int64}))
        _id = service.list_runs("src", "alpha")[0]["id"]
        _events = service.get_dataset_run("src", "alpha", _id)["events"]
        assert [e["code"] for e in _events] == ["all_null_columns"]
        assert set(_events[0]) == {"partition", "ts", "level", "code", "message"}

    def test_unknown_run_raises(self, service):
        with pytest.raises(NodeRunNotFoundError):
            service.get_dataset_run("src", "alpha", "20240101T000000Z-00000000")

    def test_malformed_id_is_not_found(self, service):
        with pytest.raises(NodeRunNotFoundError):
            service.get_dataset_run("src", "alpha", "run-missing")

    def test_unknown_source_and_dataset_raise(self, service):
        with pytest.raises(NodeSourceNotFoundError):
            service.get_dataset_run("nope", "alpha", "x")
        with pytest.raises(NodeDatasetNotFoundError):
            service.get_dataset_run("src", "nope", "x")

    def test_requires_a_running_service(self, log, vault):
        with pytest.raises(RuntimeError, match="not running"):
            _node(vault).get_dataset_run("src", "alpha", "x")


class TestRecoverRunsOnStart:
    @staticmethod
    def _leave_running(vault, owner):
        _dataset = vault.dataset("src", "alpha")
        _run = Run.new()
        _dataset.asset_write().start_run(_run, owner, WriteMode.OVERWRITE)
        return _dataset, _run

    def test_fails_the_runs_the_node_left_running(self, log, vault):
        _dataset, _run = self._leave_running(vault, "centre")
        _service = _node(vault, node="centre")
        _service.start()
        _service.stop()
        _record = _dataset.asset_read().read_run(_run.run_id)
        assert (_record.status, _record.error) == (RunStatus.FAILED, "interrupted")

    def test_keeps_the_runs_of_another_owner(self, log, vault):
        _dataset, _run = self._leave_running(vault, "fc-1")
        _service = _node(vault, node="centre")
        _service.start()
        _service.stop()
        assert _dataset.asset_read().read_run(_run.run_id).status == RunStatus.RUNNING

    def test_an_unreadable_vault_does_not_block_the_start(self, log, vault, monkeypatch):
        def _boom(self, days=None):
            raise OSError("storage down")

        monkeypatch.setattr(FakeDataset, "fail_interrupted", _boom)
        _service = _node(vault)
        _service.start()
        assert _service.is_running
        _service.stop()


class TestManifest:
    def _stored(self, vault):
        return json.loads(vault.storage.get(MANIFEST_LOCATION))

    def test_written_when_the_node_starts(self, log, vault):
        _service = _node(vault)
        _service.start()
        _service.stop()
        assert sorted(r["dataset"] for r in self._stored(vault)) == ["alpha", "beta"]

    def test_refresh_reports_what_it_wrote_and_sees_new_runs(self, service, vault):
        vault.dataset("src", "alpha").run()
        assert service.refresh_manifests() == ["v"]
        _row = next(r for r in self._stored(vault) if r["dataset"] == "alpha")
        assert _row["last_success_rows"] == 3

    def test_a_vault_that_cannot_be_written_is_logged_and_skipped(self, log, vault, monkeypatch):
        monkeypatch.setattr(
            type(vault.storage), "put", lambda self, location, data: (_ for _ in ()).throw(OSError("x"))
        )
        _service = _node(vault)
        _service.start()
        try:
            assert _service.refresh_manifests() == []
        finally:
            _service.stop()
        assert log.warning.call_args.kwargs["metadata"]["vault"] == "v"

    def test_refreshed_on_the_interval_until_stopped(self, log, vault, monkeypatch):
        _count = []
        monkeypatch.setattr(NodeService, "refresh_manifests", lambda self: _count.append(1) or [])
        _service = _node(vault, NodeServiceSetting(manifest_interval_seconds=0.05))
        _service.start()
        for _ in range(100):
            if len(_count) >= 3:
                break
            time.sleep(0.02)
        _service.stop()
        _seen = len(_count)
        assert _seen >= 3
        time.sleep(0.2)
        assert len(_count) == _seen

    def test_interval_zero_writes_only_at_start(self, log, vault, monkeypatch):
        _count = []
        monkeypatch.setattr(NodeService, "refresh_manifests", lambda self: _count.append(1) or [])
        _service = _node(vault)
        _service.start()
        time.sleep(0.1)
        _service.stop()
        assert _count == [1]


class TestMachine:
    def test_lists_the_recorded_snapshots(self, service):
        service._machine._record()
        _res = service.list_machine_snapshots()
        assert len(_res) == 1
        assert _res[0]["mem_total_mb"] > 0

    def test_hours_narrows_the_window(self, service):
        service._machine._record()
        assert len(service.list_machine_snapshots(hours=1)) == 1

    @pytest.mark.parametrize("hours", [0, -1, float("nan")])
    def test_hours_must_be_above_zero(self, service, hours):
        with pytest.raises(NodeBadRequestError):
            service.list_machine_snapshots(hours=hours)

    def test_requires_a_running_service(self, log, vault):
        _service = _node(vault)
        with pytest.raises(RuntimeError, match="not running"):
            _service.list_machine_snapshots()

    def test_machine_follows_the_node_lifecycle(self, log, vault):
        _service = _node(vault)
        assert _service._machine.state == ServiceState.CREATED
        _service.start()
        assert _service._machine.is_running
        _service.stop()
        assert _service._machine.state == ServiceState.STOPPED

    def test_uses_the_given_machine_service(self, log, vault):
        _machine = MachineService(MachineServiceSetting(interval_seconds=30))
        _service = _node(vault, machine=_machine)
        assert _service._machine is _machine


class TestQuery:
    def test_runs_a_select(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1, 2, 3]}))
        _res = service.query(_ALICE, "SELECT sum(a) AS total FROM src.alpha")
        assert _res.rows == [[6]]

    def test_partition_column_is_queryable(self, service, vault):
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2023"]}))
        _res = service.query(_ALICE, "SELECT year FROM src.beta")
        assert _res.rows == [["2023"]]

    def test_the_run_columns_are_queryable(self, service, vault):
        _record = _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        _res = service.query(_ALICE, "SELECT _frts_run_id FROM src.alpha")
        assert _res.rows == [[_record.run_id]]

    def test_every_run_of_a_partition_is_read(self, service, vault):
        _write(vault, "beta", pl.DataFrame({"a": [1], "year": ["2023"]}), Run(run_id="20240101T000000Z-00000001"))
        _write(vault, "beta", pl.DataFrame({"a": [2], "year": ["2024"]}), Run(run_id="20240102T000000Z-00000002"))
        _res = service.query(_ALICE, "SELECT year, a FROM src.beta ORDER BY year")
        assert _res.rows == [["2023", 1], ["2024", 2]]

    def test_a_caller_keeps_one_session(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        service.query(_ALICE, _SQL)
        _first = service._pool.session("alice")
        service.query(_ALICE, _SQL)
        assert service._pool.session("alice") is _first

    def test_callers_get_isolated_sessions(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        service.query(_ALICE, _SQL)
        service.query(_BOB, _SQL)
        assert service._pool.session("alice") is not service._pool.session("bob")

    def test_empty_dataset_cannot_be_queried(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        with pytest.raises(Exception, match="cannot mount src.beta"):
            service.query(_ALICE, "SELECT * FROM src.beta")

    def test_empty_dataset_does_not_break_the_others(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        assert service.query(_ALICE, "SELECT a FROM src.alpha").rows == [[1]]

    def test_catalog_failure_identifies_the_session_and_mounts(self, service, vault, log):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        service.query(_ALICE, _SQL)
        _built = next(c.kwargs["metadata"] for c in log.info.call_args_list if c.args[0] == "DRA session built")
        _ok = log.info.call_args.kwargs["metadata"]
        assert _built["datasets"] == ["src.alpha", "src.beta"]
        with pytest.raises(Exception, match="gamma"):
            service.query(_ALICE, "SELECT * FROM src.gamma")
        _failed = log.info.call_args.kwargs["metadata"]
        assert _built["session_id"] == _ok["session_id"] == _failed["session_id"]
        assert _failed["stage"] == "query"
        assert _failed["cause"] == "CatalogException"
        assert _failed["mounts"] == 2
        assert _failed["duration_ms"] >= 0
        assert _failed["session_age_s"] >= _ok["session_age_s"]

    def test_non_select_is_rejected_and_logged(self, service, vault, log):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        with pytest.raises(DRARejectedError):
            service.query(_ALICE, "DROP TABLE x")
        assert log.info.call_args.kwargs["metadata"]["caller"] == "alice"

    def test_success_is_logged_with_the_caller(self, service, vault, log):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        service.query(_ALICE, _SQL)
        _call = log.info.call_args_list[-1]
        assert _call.kwargs["metadata"]["caller"] == "alice"
        assert _call.kwargs["metrics"]["rows"] == 1

    def test_reset_sessions_builds_a_new_one(self, service, vault):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        service.query(_ALICE, _SQL)
        _first = service._pool.session("alice")
        service.reset_sessions()
        service.query(_ALICE, _SQL)
        assert service._pool.session("alice") is not _first

    def test_limits_come_from_the_setting(self, log, vault):
        _write(vault, "alpha", pl.DataFrame({"a": list(range(50))}))
        _service = _node(vault, NodeServiceSetting(dra={"max_rows": 5}, manifest_interval_seconds=0))
        _service.start()
        try:
            _res = _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        assert len(_res.rows) == 5
        assert _res.truncated_by == "rows"


class TestQueryRefresh:
    @staticmethod
    def _fake_session(refreshed_at: float = 0.0) -> MagicMock:
        _session = MagicMock(
            session_id="test",
            created_at_monotonic=time.monotonic(),
            names=["src.alpha"],
            has_secrets=True,
            refreshed_at=refreshed_at,
        )
        _session.query.return_value = DRADataResult(
            columns=["a"],
            types=["BIGINT"],
            rows=[[1]],
            truncated=False,
            truncated_by=None,
            elapsed_ms=0.0,
        )
        return _session

    @staticmethod
    def _serve(monkeypatch, vault, session, **dra) -> NodeService:
        monkeypatch.setattr(NodeService, "_build_session", lambda self: session)
        _service = _node(vault, NodeServiceSetting(dra=dra, manifest_interval_seconds=0))
        _service.start()
        monkeypatch.setattr("app.service.node.service.service.dataset_mount", lambda v, d: f"mount:{d.name}")
        return _service

    def test_file_session_is_never_refreshed(self, service, vault, monkeypatch):
        _write(vault, "alpha", pl.DataFrame({"a": [1]}))
        _spy = MagicMock()
        monkeypatch.setattr(DRASession, "refresh", _spy)
        service.query(_ALICE, _SQL)
        service.query(_ALICE, _SQL)
        _spy.assert_not_called()

    def test_stale_session_is_refreshed_with_fresh_mounts(self, log, vault, monkeypatch):
        _session = self._fake_session(refreshed_at=time.monotonic() - 1000)
        _service = self._serve(monkeypatch, vault, _session, refresh_interval_seconds=60)
        try:
            _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        _session.refresh.assert_called_once_with({"src.alpha": "mount:alpha"})

    def test_recent_session_is_not_refreshed(self, log, vault, monkeypatch):
        _session = self._fake_session(refreshed_at=time.monotonic())
        _service = self._serve(monkeypatch, vault, _session, refresh_interval_seconds=3600)
        try:
            _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        _session.refresh.assert_not_called()
        _session.query.assert_called_once()

    def test_zero_interval_refreshes_before_every_query(self, log, vault, monkeypatch):
        _session = self._fake_session(refreshed_at=time.monotonic())
        _service = self._serve(monkeypatch, vault, _session, refresh_interval_seconds=0)
        try:
            _service.query(_ALICE, _SQL)
            _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        assert _session.refresh.call_count == 2

    def test_refresh_runs_before_the_query(self, log, vault, monkeypatch):
        _session = self._fake_session(refreshed_at=0.0)
        _order: list[str] = []
        _result = _session.query.return_value

        def _query(sql):
            _order.append("query")
            return _result

        _session.refresh.side_effect = lambda mounts: _order.append("refresh")
        _session.query.side_effect = _query
        _service = self._serve(monkeypatch, vault, _session, refresh_interval_seconds=0)
        try:
            _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        assert _order == ["refresh", "query"]

    def test_refresh_error_fails_the_query_and_is_logged(self, log, vault, monkeypatch):
        _session = self._fake_session(refreshed_at=0.0)
        _session.refresh.side_effect = DRARefreshError("cannot refresh credentials of src.alpha: IOException")
        _service = self._serve(monkeypatch, vault, _session, refresh_interval_seconds=0)
        try:
            with pytest.raises(DRARefreshError):
                _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        _session.query.assert_not_called()
        _failed = next(c for c in log.info.call_args_list if c.args[0] == "query failed: alice")
        assert _failed.kwargs["metadata"]["error"] == "DRARefreshError"

    def test_provider_failure_becomes_a_refresh_error_without_its_message(self, log, vault, monkeypatch):
        _session = self._fake_session(refreshed_at=0.0)
        _service = self._serve(monkeypatch, vault, _session, refresh_interval_seconds=0)

        def _boom(v, d):
            raise RuntimeError("secret-token-xyz")

        monkeypatch.setattr("app.service.node.service.service.dataset_mount", _boom)
        try:
            with pytest.raises(DRARefreshError) as _info:
                _service.query(_ALICE, _SQL)
        finally:
            _service.stop()
        assert "secret-token-xyz" not in str(_info.value)
        assert "RuntimeError" in str(_info.value)
        _session.query.assert_not_called()


@pytest.fixture
def pooled(log, vault):
    _write(vault, "alpha", pl.DataFrame({"a": [1]}))
    _services: list[NodeService] = []

    def _make(**dra):
        _service = _node(vault, NodeServiceSetting(dra=dra, manifest_interval_seconds=0))
        _service.start()
        _services.append(_service)
        return _service

    yield _make
    for _service in _services:
        _service.stop()


class TestSessionPool:
    def test_pool_limits_come_from_the_setting(self, pooled):
        _service = pooled(max_sessions=1)
        _service.query(_ALICE, _SQL)
        _service.query(_BOB, _SQL)
        assert _service._pool.keys() == ["bob"]

    def test_eviction_is_logged(self, pooled, log):
        _service = pooled(max_sessions=1)
        _service.query(_ALICE, _SQL)
        _service.query(_BOB, _SQL)
        _meta = [c.kwargs.get("metadata", {}) for c in log.info.call_args_list]
        assert {"caller": "alice", "reason": "lru"} in _meta

    def test_a_busy_pool_rejects_and_logs(self, pooled, log):
        _service = pooled(max_sessions=1)
        with _service._pool.lease("alice"):
            with pytest.raises(DRABusyError):
                _service.query(_BOB, _SQL)
        assert log.info.call_args.kwargs["metadata"]["error"] == "DRABusyError"

    def test_health_counts_busy_sessions(self, pooled):
        _service = pooled()
        _service.query(_ALICE, _SQL)
        with _service._pool.lease("bob"):
            _health = _service.health()
        assert _health["sessions"] == 2
        assert _health["busy_sessions"] == 1

    def test_a_failed_query_releases_the_session(self, pooled):
        _service = pooled(max_sessions=1)
        with pytest.raises(DRARejectedError):
            _service.query(_ALICE, "DROP TABLE x")
        assert _service.health()["busy_sessions"] == 0


class TestMounts:
    def test_a_local_mount_is_scoped_to_the_partitions_folder(self, vault):
        from app.service.node.service.mounts import dataset_mount

        _mount = dataset_mount(vault, vault.dataset("src", "beta"))
        assert _mount.scheme == "file"
        assert _mount.scope.endswith("/sources/src/datasets/beta/origin/partitions/")
        assert _mount.pattern == _mount.scope + "year=*/*.parquet"
        assert _mount.partitions == ["year"]

    def test_a_vault_without_a_setting_is_refused(self, vault):
        from app.service.node.service.mounts import dataset_mount

        vault.setting = None
        with pytest.raises(ValueError, match="without a setting"):
            dataset_mount(vault, vault.dataset("src", "alpha"))
