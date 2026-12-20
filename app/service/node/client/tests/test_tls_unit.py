from __future__ import annotations

import shutil
import socket
import subprocess
import threading
import time
from unittest.mock import MagicMock

import pytest
import uvicorn

from app.service._common.auth import TokenAuth
from app.service.node.client.httpnode import HttpNodeClient
from app.service.node.service import http as node_http
from app.service.node.service.errors import NodeUnavailableError
from app.service.node.service.http import create_app
from app.setting.service import AuthSetting, NodeServiceSetting

_KEY = "k" * 32


def _make_cert(dir_, ip: str = "127.0.0.1", name: str = "node"):
    _crt, _key = dir_ / f"{name}.crt", dir_ / f"{name}.key"
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650",
            "-keyout", str(_key), "-out", str(_crt), "-subj", f"/CN={ip}",
            "-addext", f"subjectAltName=IP:{ip}",
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return _crt, _key


def _free_port() -> int:
    with socket.socket() as _s:
        _s.bind(("127.0.0.1", 0))
        return _s.getsockname()[1]


class TestServe:
    def test_certificate_and_key_reach_uvicorn(self, monkeypatch):
        _run = MagicMock()
        monkeypatch.setattr(node_http.uvicorn, "run", _run)
        _service = MagicMock()
        _service.setting = NodeServiceSetting(host="0.0.0.0", tls_certfile="/c.crt", tls_keyfile="/c.key")
        node_http.serve(_service, TokenAuth(AuthSetting()))
        _kwargs = _run.call_args.kwargs
        assert (_kwargs["ssl_certfile"], _kwargs["ssl_keyfile"]) == ("/c.crt", "/c.key")

    def test_no_tls_passes_none(self, monkeypatch):
        _run = MagicMock()
        monkeypatch.setattr(node_http.uvicorn, "run", _run)
        _service = MagicMock()
        _service.setting = NodeServiceSetting()
        node_http.serve(_service, TokenAuth(AuthSetting()))
        _kwargs = _run.call_args.kwargs
        assert _kwargs["ssl_certfile"] is None
        assert _kwargs["ssl_keyfile"] is None


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is needed to make a certificate")
class TestOverTheWire:
    @pytest.fixture
    def node(self, service, tmp_path):
        _crt, _key = _make_cert(tmp_path)
        _port = _free_port()
        _auth = TokenAuth(AuthSetting(tokens=[{"name": "alice", "token": _KEY}]))
        _server = uvicorn.Server(
            uvicorn.Config(
                create_app(service, _auth),
                host="127.0.0.1",
                port=_port,
                ssl_certfile=str(_crt),
                ssl_keyfile=str(_key),
                log_level="warning",
            )
        )
        _thread = threading.Thread(target=_server.run, daemon=True)
        _thread.start()
        for _ in range(100):
            if _server.started:
                break
            time.sleep(0.05)
        assert _server.started
        yield f"https://127.0.0.1:{_port}", _crt, _auth
        _server.should_exit = True
        _thread.join(timeout=5)

    def test_trusted_certificate_connects(self, node):
        _endpoint, _crt, _auth = node
        with HttpNodeClient(endpoint=_endpoint, token=_auth.token("alice"), ca_file=str(_crt)) as _client:
            assert _client.health()

    def test_pem_text_connects(self, node):
        _endpoint, _crt, _auth = node
        with HttpNodeClient(endpoint=_endpoint, token=_auth.token("alice"), ca_pem=_crt.read_text()) as _client:
            assert _client.health()

    def test_self_signed_certificate_is_refused_without_it(self, node):
        _endpoint, _, _auth = node
        with HttpNodeClient(endpoint=_endpoint, token=_auth.token("alice")) as _client:
            with pytest.raises(NodeUnavailableError, match="SSLCertVerificationError|ConnectError"):
                _client.health()

    def test_another_certificate_is_refused(self, node, tmp_path):
        _endpoint, _, _auth = node
        _other, _ = _make_cert(tmp_path, name="other")
        with HttpNodeClient(endpoint=_endpoint, token=_auth.token("alice"), ca_file=str(_other)) as _client:
            with pytest.raises(NodeUnavailableError):
                _client.health()
