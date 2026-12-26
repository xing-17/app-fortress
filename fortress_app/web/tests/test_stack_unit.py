from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

from fortress_app.auth.tests.test_access_unit import AUDIENCE, TEAM, FakeKeys
from fortress_app.conftest import VaultKit
from fortress_app.service.stack import Listener, NodeStack
from fortress_app.setting import NodeSetting
from fortress_app.web.shape import Shape


@pytest.fixture(scope="module")
def keys() -> FakeKeys:
    return FakeKeys()


@pytest.fixture
def stack(
    tmp_path: Path,
    vault_root: Path,
    kit: VaultKit,
    keys: FakeKeys,
):
    kit.write()
    _stack: NodeStack = NodeStack(
        NodeSetting.model_validate(
            {
                "name": "main",
                "secret": "s" * 32,
                "work_dir": tmp_path / "work",
                "vaults": [{"name": "v", "kind": "fortress", "filesystem": "local", "bucket": str(vault_root)}],
                "hub": {
                    "access": {"team_domain": TEAM, "users": {"alice": "alice@example.com"}},
                    "web": {"port": 8802, "public_hosts": ["web.example"], "audience": AUDIENCE},
                    "mcp": {"port": 8801, "audience": AUDIENCE},
                },
            }
        ),
        keys=keys,
    )
    yield _stack
    _stack.fleet.stop()
    _stack.service.stop()


def _app(
    stack: NodeStack,
    name: str,
):
    _listener: Listener = next(_l for _l in stack.listeners() if _l.name == name)
    return _listener.app


def _local(
    stack: NodeStack,
) -> TestClient:
    return TestClient(_app(stack, "web"), base_url="http://127.0.0.1:8802", client=("127.0.0.1", 5000))


class TestWebConsole:
    def test_loopback_needs_no_login_but_a_tunnel_does(
        self,
        stack: NodeStack,
        keys: FakeKeys,
    ):
        _client: TestClient = _local(stack)
        assert _client.get("/").status_code == 200
        assert _client.get("/", headers={"cf-connecting-ip": "1.2.3.4"}).status_code == 401
        assert _client.get("/", headers={"host": "web.example"}).status_code == 401
        assert _client.get("/", headers={"host": "evil.example"}).status_code == 421
        assert _client.post("/api/query", json={}, headers={"origin": "https://evil.example"}).status_code == 403
        _signed: dict = {"host": "web.example", "cf-access-jwt-assertion": keys.assertion()}
        assert _client.get("/", headers=_signed).status_code == 200
        # A bad assertion never falls back to loopback
        assert _client.get("/", headers={"cf-access-jwt-assertion": "x.y.z"}).status_code == 401

    def test_pages_render_and_query(
        self,
        stack: NodeStack,
    ):
        _client: TestClient = _local(stack)
        _run_id: str = stack.service.runs("v", "demo", "sample_daily")[0]["run_id"]
        for _path in (
            "/data?q=sample",
            "/data/main/v/demo/sample_daily",
            f"/data/main/v/demo/sample_daily/runs/{_run_id}",
            "/nodes",
            "/nodes/main",
        ):
            _response = _client.get(_path)
            assert _response.status_code == 200, (_path, _response.text)
        assert _client.get("/data/main/v/demo/nope").status_code == 404

        try:
            raise RuntimeError("<shown on the node page>")
        except RuntimeError:
            stack.service.log.logger.exception("boom")
        assert "RuntimeError: &lt;shown on the node page&gt;" in _client.get("/nodes/main").text

        _page: dict = _client.post("/api/query", json={"sql": "select sum(v) from v.demo.sample_daily"}).json()
        assert (_page["node"], _page["rows"]) == ("main", [[3]])
        assert _client.get(f"/api/query/{_page['query_id']}").json()["rows"] == [[3]]

    def test_data_page_filters_by_node_and_shows_age(
        self,
        stack: NodeStack,
    ):
        _client: TestClient = _local(stack)
        _html: str = _client.get("/data?node=main&q=sample").text
        assert 'href="/data?q=sample"' in _html
        assert 'class="chip on" href="/data?node=main&amp;q=sample"' in _html
        assert "(0 DAYS ago)" in _html


class TestShape:
    def test_days_ago_counts_calendar_days_of_the_display_timezone(self):
        _zone: ZoneInfo = ZoneInfo("Australia/Sydney")
        _now: datetime = datetime(2026, 12, 25, 0, 30, tzinfo=_zone)
        # 23:30 the evening before in Sydney, an hour earlier
        assert Shape.days_ago("2026-12-24T12:30:00+00:00", _zone, _now) == "(1 DAYS ago)"
        assert Shape.days_ago(None, _zone, _now) == ""


class TestMcp:
    def test_tools_need_an_assertion_and_answer_as_that_user(
        self,
        stack: NodeStack,
        keys: FakeKeys,
    ):
        _headers: dict = {
            "accept": "application/json, text/event-stream",
            "cf-access-jwt-assertion": keys.assertion(),
        }

        def _call(
            tool: str,
            arguments: dict,
        ) -> dict:
            _response = _client.post(
                "/",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": arguments},
                },
                headers=_headers,
            )
            assert _response.status_code == 200, _response.text
            return _response.json()["result"]

        with TestClient(_app(stack, "mcp"), base_url="http://localhost:8801") as _client:
            assert _client.post("/", json={}).status_code == 401
            _result: dict = _call("query", {"sql": "select sum(v) from v.demo.sample_daily"})
            assert json.loads(_result["content"][0]["text"])["rows"] == [[3]]
            _failed: dict = _call("describe_dataset", {"dataset": "v.demo.nope"})
            assert _failed["isError"] and "no dataset v.demo.nope" in _failed["content"][0]["text"]

        _log: list = [_r for _r in stack.service.logs() if _r["message"] == "tool ok: query"]
        assert _log[0]["metadata"]["caller"] == "alice"
