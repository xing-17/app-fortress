from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from fortress_app.conftest import VaultKit
from fortress_app.errors import NodeNotFoundError, PeerUnauthorizedError, PeerUnavailableError
from fortress_app.peer.http.peer import HttpPeer
from fortress_app.service.http import NodeHttp
from fortress_app.service.service import NodeService
from fortress_app.setting import NodeSetting, PeerSetting

_SECRET: str = "p" * 32


@pytest.fixture
def remote(
    tmp_path: Path,
    vault_root: Path,
    kit: VaultKit,
):
    kit.write()
    _service: NodeService = NodeService(
        NodeSetting.model_validate(
            {
                "name": "remote",
                "secret": _SECRET,
                "work_dir": tmp_path / "remote",
                "vaults": [{"name": "v", "kind": "fortress", "filesystem": "local", "bucket": str(vault_root)}],
            }
        )
    )
    yield TestClient(NodeHttp(_service).build())
    _service.stop()


def _peer(
    client: httpx.Client,
    secret: str = _SECRET,
) -> HttpPeer:
    return HttpPeer(
        PeerSetting(name="remote", endpoint="https://node.example", secret=secret),
        client=client,
    )


class TestHttpPeer:
    def test_reads_and_queries_a_node_as_the_caller(
        self,
        remote: TestClient,
    ):
        _node: HttpPeer = _peer(remote)
        assert [_d["dataset"] for _d in _node.datasets()] == ["sample_daily"]
        _page: dict = _node.submit_query("alice", "select sum(v) from v.demo.sample_daily")
        assert _page["rows"] == [[3]]
        with pytest.raises(NodeNotFoundError):
            _node.fetch_query("bob", _page["query_id"])

    def test_node_errors_come_back_as_they_were_raised(
        self,
        remote: TestClient,
    ):
        with pytest.raises(NodeNotFoundError, match="nope"):
            _peer(remote).dataset("v", "demo", "nope")
        with pytest.raises(PeerUnauthorizedError):
            _peer(remote, secret="q" * 32).status()

    def test_unreachable_node_and_login_redirect(self):
        def _down(
            request: httpx.Request,
        ) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        with pytest.raises(PeerUnavailableError):
            _peer(httpx.Client(base_url="https://n", transport=httpx.MockTransport(_down))).status()
        _login = httpx.MockTransport(lambda _r: httpx.Response(302, headers={"location": "https://login"}))
        with pytest.raises(PeerUnauthorizedError):
            _peer(httpx.Client(base_url="https://n", transport=_login)).status()

    def test_plain_http_is_only_for_loopback(self):
        with pytest.raises(ValueError, match="https"):
            PeerSetting(name="x", endpoint="http://10.0.0.1:8800", secret=_SECRET)
