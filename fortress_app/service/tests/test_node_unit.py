from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from fortress_app.conftest import OtherDataset, VaultKit
from fortress_app.service.http import NodeHttp
from fortress_app.service.service import NodeService
from fortress_app.setting import NodeSetting

_SECRET: str = "s" * 32


def _service(
    tmp_path: Path,
    vault: dict,
) -> NodeService:
    return NodeService(
        NodeSetting.model_validate(
            {
                "name": "test",
                "secret": _SECRET,
                "work_dir": tmp_path / "work",
                "catalog_cache_seconds": 0,
                "vaults": [vault],
            }
        )
    )


def _client(
    service: NodeService,
    caller: str = "alice",
) -> TestClient:
    return TestClient(
        NodeHttp(service).build(),
        headers={"Authorization": f"Bearer {_SECRET}", "X-Fortress-Caller": caller},
    )


def _query(
    client: TestClient,
    sql: str,
    **extra,
) -> dict:
    _response = client.post("/internal/query", json={"sql": sql, **extra})
    assert _response.status_code == 200, _response.text
    return _response.json()


@pytest.fixture
def service(
    tmp_path: Path,
    vault_root: Path,
    kit: VaultKit,
):
    kit.write()
    _built: NodeService = _service(
        tmp_path,
        {"name": "v", "kind": "fortress", "filesystem": "local", "bucket": str(vault_root)},
    )
    yield _built
    _built.stop()


class TestNodeHttp:
    def test_only_health_is_open_and_the_secret_is_the_bearer(
        self,
        service: NodeService,
    ):
        _client_: TestClient = TestClient(NodeHttp(service).build())
        assert _client_.get("/health").status_code == 200
        assert _client_.get("/internal/status").status_code == 401
        assert _client_.get("/internal/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
        _ok = _client_.get("/internal/status", headers={"Authorization": f"Bearer {_SECRET}"})
        assert _ok.status_code == 200

    def test_catalog_answers_from_the_files(
        self,
        service: NodeService,
    ):
        _client_: TestClient = _client(service)
        _status: dict = _client_.get("/internal/status").json()
        assert _status["sources"] == [
            {"name": "demo", "vault": "v", "region": "local", "dataset_count": 1, "failed": []}
        ]

        _detail: dict = _client_.get("/internal/datasets/v/demo/sample_daily").json()
        assert _detail["queryable"] is True
        assert _detail["quality"]["rows"] == 2
        assert [_c["name"] for _c in _detail["columns"]] == ["date", "v"]

        _runs: list = _client_.get("/internal/datasets/v/demo/sample_daily/runs").json()
        _run: dict = _client_.get(f"/internal/datasets/v/demo/sample_daily/runs/{_runs[0]['run_id']}").json()
        assert _run["owner"] == "fn-demo"
        assert [_f["partition"] for _f in _run["files"]] == ["date=2026-01-01", "date=2026-01-02"]

        assert _client_.get("/internal/datasets/v/demo/nope").status_code == 404
        assert _client_.get("/internal/datasets/v/demo/sample_daily/runs/..%2F..").status_code == 404

    def test_result_is_paged_and_only_its_caller_reads_it(
        self,
        service: NodeService,
    ):
        _client_: TestClient = _client(service)
        _first: dict = _query(_client_, "select v from v.demo.sample_daily order by v", page_rows=1)
        assert (_first["rows"], _first["total_rows"], _first["next_cursor"]) == ([[1]], 2, 1)

        _path: str = f"/internal/query/{_first['query_id']}"
        _second: dict = _client_.get(_path, params={"cursor": 1, "page_rows": 1}).json()
        assert (_second["rows"], _second["next_cursor"]) == ([[2]], None)
        assert _client(service, "bob").get(_path).status_code == 404
        assert _client_.get(_path, params={"page_rows": 1001}).status_code == 400

    def test_a_live_session_sees_compaction_and_new_datasets(
        self,
        service: NodeService,
        kit: VaultKit,
    ):
        _client_: TestClient = _client(service)
        _sql: str = "select sum(v) from v.demo.sample_daily"
        assert _query(_client_, _sql)["rows"] == [[3]]

        kit.write(rows={"date": ["2026-01-02"], "v": [10]})
        assert _query(_client_, _sql)["rows"] == [[11]]

        kit.write(klass=OtherDataset, rows={"date": ["2026-01-01"], "v": [7]})
        assert _query(_client_, "select v from v.demo.other_daily")["rows"] == [[7]]

    def test_query_log_links_the_session_and_says_why_it_failed(
        self,
        service: NodeService,
    ):
        _client_: TestClient = _client(service)
        _query(_client_, "select v from v.demo.sample_daily")
        assert _client_.post("/internal/query", json={"sql": "select nope from v.demo.sample_daily"}).status_code == 400

        _rows: list = service.logs()
        (_created,) = [_r for _r in _rows if _r["message"] == "dra session created: alice"]
        (_ok,) = [_r for _r in _rows if _r["message"] == "query ok: alice"]
        (_failed,) = [_r for _r in _rows if _r["message"] == "query failed: alice"]
        assert _ok["metadata"]["session_id"] == _created["metadata"]["session_id"]
        assert _ok["metadata"]["datasets"] == ["v.demo.sample_daily"]
        assert (_failed["level"], _failed["metadata"]["error"]) == ("INFO", "DRAQueryError")
        assert "nope" in _failed["metadata"]["message"]

    def test_unexpected_errors_log_their_message_and_traceback(
        self,
        service: NodeService,
        monkeypatch: pytest.MonkeyPatch,
    ):
        def _break(*_args) -> None:
            raise RuntimeError("disk on fire")

        monkeypatch.setattr(service.catalog, "datasets", _break)
        monkeypatch.setattr(service.catalog, "mounts", _break)
        _client_: TestClient = TestClient(
            NodeHttp(service).build(),
            headers={"Authorization": f"Bearer {_SECRET}", "X-Fortress-Caller": "alice"},
            raise_server_exceptions=False,
        )
        assert _client_.get("/internal/datasets").json() == {"error": "internal error"}
        assert _client_.post("/internal/query", json={"sql": "select 1"}).status_code == 500

        _rows: list = service.logs()
        for _message in ("unhandled RuntimeError: GET /internal/datasets", "query failed: alice"):
            (_row,) = [_r for _r in _rows if _r["message"] == _message]
            assert _row["metadata"]["message"] == "disk on fire"
            assert "in _break" in _row["exception"]

    def test_engine_reads_only_the_compact_snapshot(
        self,
        service: NodeService,
        kit: VaultKit,
        vault_root: Path,
    ):
        kit.write(klass=OtherDataset, compact=False)
        _client_: TestClient = _client(service)
        _origin: str = f"{vault_root.resolve()}/sources/demo/datasets/sample_daily/origin/partitions/*/*.parquet"
        for _sql, _message in (
            (f"select * from read_parquet('{_origin}')", "Permission"),
            ("select * from v.demo.other_daily", "compact"),
            ("drop view v.demo.sample_daily", "not supported"),
        ):
            _response = _client_.post("/internal/query", json={"sql": _sql})
            assert _response.status_code == 400, _sql
            assert _message in _response.json()["message"]


class TestNodeS3:
    def test_queries_an_s3_vault(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        from fortress_region import Fortress
        from moto.server import ThreadedMotoServer

        for _name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
            monkeypatch.setenv(_name, "testing")
        monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
        monkeypatch.delenv("AWS_PROFILE", raising=False)

        _server: ThreadedMotoServer = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
        _server.start()
        try:
            _host, _port = _server.get_host_and_port()
            _endpoint: str = f"http://{_host}:{_port}"
            import boto3

            boto3.client("s3", region_name="us-east-1", endpoint_url=_endpoint).create_bucket(Bucket="lake")
            VaultKit(Fortress(filesystem="s3", bucket="lake", region="us-east-1", endpoint=_endpoint)).write()

            _built: NodeService = _service(
                tmp_path,
                {
                    "name": "v",
                    "kind": "fortress",
                    "filesystem": "s3",
                    "bucket": "lake",
                    "region": "us-east-1",
                    "endpoint": _endpoint,
                },
            )
            try:
                assert _query(_client(_built), "select sum(v) from v.demo.sample_daily")["rows"] == [[3]]
            finally:
                _built.stop()
        finally:
            _server.stop()
