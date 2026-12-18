from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from starlette.testclient import TestClient

from app.internal.logstream import LogStream
from app.service._common.auth import TokenAuth
from app.service.node.client.httpnode import HttpNodeClient
from app.service.node.client.localnode import LocalNodeClient
from app.service.node.service.http import create_app
from app.service.node.service.service import NodeService
from app.service.node.tests.support import build_vault, write_dataset
from app.setting.service import AuthSetting, NodeServiceSetting

_KEY = "k" * 32


@pytest.fixture
def log(monkeypatch):
    _log = MagicMock(spec=LogStream)
    monkeypatch.setattr(LogStream, "from_setting", classmethod(lambda cls, setting: _log))
    return _log


@pytest.fixture
def vault(tmp_path):
    return build_vault(tmp_path)


@pytest.fixture
def service(log, vault):
    _service = NodeService(NodeServiceSetting(manifest_interval_seconds=0), {"v": vault})
    _service.start()
    yield _service
    _service.stop()


@pytest.fixture
def auth():
    return TokenAuth(AuthSetting(tokens=[{"name": "alice", "token": _KEY}]))


@pytest.fixture
def app_client(service, auth):
    # Not raising server exceptions so a 500 reaches the client like it would over the network
    return TestClient(create_app(service, auth), raise_server_exceptions=False)


@pytest.fixture(params=["local", "http"])
def client(request, service, auth, app_client):
    if request.param == "local":
        _client = LocalNodeClient(service)
    else:
        _client = HttpNodeClient(
            endpoint="http://testserver",
            token=auth.token("alice"),
            client=app_client,
        )
    yield _client
    _client.close()


def write_dataset_run(vault, dataset, df, run=None):
    return write_dataset(vault, "src", dataset, df, run)
