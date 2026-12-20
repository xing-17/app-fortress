from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.setting.service import NodeEndpointSetting, NodeServiceSetting, ServicesSetting

_TLS = {"tls_certfile": "/etc/node.crt", "tls_keyfile": "/etc/node.key"}


class TestNodeTls:
    def test_off_by_default(self):
        _node = NodeServiceSetting()
        assert _node.tls_certfile is None
        assert _node.tls_keyfile is None

    def test_other_host_with_tls(self):
        assert NodeServiceSetting(host="0.0.0.0", **_TLS).tls_keyfile == "/etc/node.key"

    @pytest.mark.parametrize("only", ["tls_certfile", "tls_keyfile"])
    def test_cert_and_key_go_together(self, only):
        with pytest.raises(ValidationError, match="go together"):
            NodeServiceSetting(**{only: _TLS[only]})


class TestEndpointCa:
    def test_ca_file_or_pem_with_https(self):
        assert NodeEndpointSetting(name="ynt", endpoint="https://1.2.3.4:8443", ca_file="/etc/ca.pem").ca_file
        assert NodeEndpointSetting(name="ynt", endpoint="https://1.2.3.4:8443", ca_pem="-----BEGIN").ca_pem

    def test_both_raise(self):
        with pytest.raises(ValidationError, match="not both"):
            NodeEndpointSetting(name="ynt", endpoint="https://1.2.3.4:8443", ca_file="/a", ca_pem="b")

    def test_ca_needs_https(self):
        with pytest.raises(ValidationError, match="https"):
            NodeEndpointSetting(name="ynt", endpoint="http://1.2.3.4:8443", ca_file="/a")


class TestLocalNodeBinding:
    def test_plain_node_is_reached_over_http(self):
        _services = ServicesSetting()
        _services.bind_local_node("snt")
        _node = _services.mcphost.nodes[0]
        assert _node.endpoint == "http://127.0.0.1:8800"
        assert _node.ca_file is None

    def test_tls_node_is_reached_over_https_trusting_its_own_certificate(self):
        _services = ServicesSetting.model_validate({"node": {"host": "0.0.0.0", "port": 8443, **_TLS}})
        _services.bind_local_node("ynt")
        for _host in (_services.mcphost, _services.webhost):
            assert _host.nodes[0].endpoint == "https://127.0.0.1:8443"
            assert _host.nodes[0].ca_file == "/etc/node.crt"
