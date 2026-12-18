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


@pytest.fixture
def log(monkeypatch):
    _log = MagicMock(spec=LogStream)
    monkeypatch.setattr(LogStream, "from_setting", classmethod(lambda cls, setting: _log))
    return _log


@pytest.fixture
def vault(tmp_path):
    return build_vault(tmp_path)


@pytest.fixture
def node_service(log, vault):
    _service = NodeService(NodeServiceSetting(manifest_interval_seconds=0), {"v": vault})
    _service.start()
    yield _service
    _service.stop()


@pytest.fixture
def node_auth():
    return TokenAuth(AuthSetting(tokens=[{"name": "mcphost", "token": "k" * 32}]))


@pytest.fixture
def user_auth():
    return TokenAuth(AuthSetting(tokens=[{"name": "phone", "token": "u" * 32}]))


@pytest.fixture(params=["local", "http"])
def node_client(request, node_service, node_auth):
    if request.param == "local":
        _client = LocalNodeClient(node_service)
    else:
        _app = TestClient(create_app(node_service, node_auth), raise_server_exceptions=False)
        _client = HttpNodeClient(
            endpoint="http://testserver",
            token=node_auth.token("mcphost"),
            client=_app,
        )
    yield _client
    _client.close()


def write_dataset_run(vault, dataset, df, run=None):
    return write_dataset(vault, "src", dataset, df, run)
