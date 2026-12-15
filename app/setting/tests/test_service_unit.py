from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.internal.constant.servicekind import ServiceKind
from app.setting.service import (
    AuthSetting,
    DRASetting,
    MachineServiceSetting,
    McpHostServiceSetting,
    NodeEndpointSetting,
    NodeServiceSetting,
    ServicesSetting,
    TokenSetting,
    WebHostServiceSetting,
)


class TestServiceDefaults:
    def test_kinds_are_fixed(self):
        assert MachineServiceSetting().kind == ServiceKind.MACHINE
        assert NodeServiceSetting().kind == ServiceKind.NODE
        assert McpHostServiceSetting().kind == ServiceKind.MCPHOST
        assert WebHostServiceSetting().kind == ServiceKind.WEBHOST

    def test_default_ports(self):
        assert NodeServiceSetting().port == 8800
        assert McpHostServiceSetting().port == 8801
        assert WebHostServiceSetting().port == 8802

    def test_default_log_derived_from_kind(self):
        _log = NodeServiceSetting().log
        assert _log.name == "node"
        assert _log.tags["service"] == "node"

    def test_kind_tag_is_not_overridable(self):
        assert NodeServiceSetting(tags={"kind": "x"}).tags["kind"] == ServiceKind.NODE

    @pytest.mark.parametrize("port", [0, 65536])
    def test_invalid_port_raises(self, port):
        with pytest.raises(ValidationError):
            NodeServiceSetting(port=port)

    def test_wrong_kind_raises(self):
        with pytest.raises(ValidationError):
            NodeServiceSetting(kind="mcphost")


class TestMachineSetting:
    def test_defaults_are_a_snapshot_a_minute_for_twelve_hours(self):
        _setting = MachineServiceSetting()
        assert _setting.interval_seconds == 60
        assert _setting.retention_hours == 12.0
        assert _setting.max_snapshots == 720

    def test_max_snapshots_follows_the_two_settings(self):
        _setting = MachineServiceSetting(interval_seconds=30, retention_hours=2)
        assert _setting.max_snapshots == 240

    def test_max_snapshots_rounds_up(self):
        assert MachineServiceSetting(interval_seconds=60, retention_hours=0.02).max_snapshots == 2

    @pytest.mark.parametrize("field, value", [("interval_seconds", 0), ("retention_hours", 0), ("retention_hours", -1)])
    def test_invalid_values_raise(self, field, value):
        with pytest.raises(ValidationError):
            MachineServiceSetting(**{field: value})

    def test_too_many_snapshots_raise(self):
        with pytest.raises(ValidationError, match="exceed"):
            MachineServiceSetting(interval_seconds=1, retention_hours=100)

    def test_loaded_through_services_setting(self):
        _services = ServicesSetting.model_validate({"machine": {"interval_seconds": 120, "retention_hours": 24}})
        assert _services.machine.max_snapshots == 720


class TestHostNodes:
    @pytest.mark.parametrize("cls", [McpHostServiceSetting, WebHostServiceSetting])
    def test_default_nodes_is_single_local_node(self, cls):
        _nodes = cls().nodes
        assert [(n.name, n.endpoint) for n in _nodes] == [("centre", "http://127.0.0.1:8800")]

    @pytest.mark.parametrize("cls", [McpHostServiceSetting, WebHostServiceSetting])
    def test_multiple_nodes(self, cls):
        _setting = cls(
            nodes=[
                {"name": "snt", "endpoint": "http://127.0.0.1:8800"},
                {"name": "centre", "endpoint": "https://centre.example.com"},
            ]
        )
        assert [n.name for n in _setting.nodes] == ["snt", "centre"]
        assert isinstance(_setting.nodes[0], NodeEndpointSetting)

    @pytest.mark.parametrize("cls", [McpHostServiceSetting, WebHostServiceSetting])
    def test_duplicate_node_names_raise(self, cls):
        with pytest.raises(ValidationError, match="duplicate"):
            cls(
                nodes=[
                    {"name": "snt", "endpoint": "http://a"},
                    {"name": "snt", "endpoint": "http://b"},
                ]
            )

    @pytest.mark.parametrize("cls", [McpHostServiceSetting, WebHostServiceSetting])
    def test_empty_nodes_raise(self, cls):
        with pytest.raises(ValidationError):
            cls(nodes=[])

    def test_node_requires_name_and_endpoint(self):
        with pytest.raises(ValidationError):
            NodeEndpointSetting(name="snt")
        with pytest.raises(ValidationError):
            NodeEndpointSetting(endpoint="http://a")

    def test_node_empty_strings_raise(self):
        with pytest.raises(ValidationError):
            NodeEndpointSetting(name="", endpoint="http://a")
        with pytest.raises(ValidationError):
            NodeEndpointSetting(name="snt", endpoint="")

    def test_node_service_has_no_nodes(self):
        assert not hasattr(NodeServiceSetting(), "nodes")


class TestDRASetting:
    def test_defaults(self):
        _s = NodeServiceSetting().dra
        assert (_s.timeout_seconds, _s.max_rows, _s.max_result_mb, _s.memory_limit_mb, _s.threads) == (
            30,
            10_000,
            128,
            1024,
            4,
        )

    def test_override_from_dict(self):
        _s = ServicesSetting.from_dict({"node": {"dra": {"timeout_seconds": 5, "max_result_mb": 16}}})
        assert _s.node.dra.timeout_seconds == 5
        assert _s.node.dra.max_result_mb == 16
        assert _s.node.dra.max_rows == 10_000

    @pytest.mark.parametrize(
        "field, value",
        [("timeout_seconds", 0), ("max_rows", 0), ("max_result_mb", 0), ("memory_limit_mb", 8), ("threads", 0)],
    )
    def test_invalid_limits_raise(self, field, value):
        with pytest.raises(ValidationError):
            DRASetting(**{field: value})


_SECRET = "s" * 32


class TestAuthSetting:
    def test_defaults(self):
        assert NodeServiceSetting().auth.tokens == []

    def test_from_yaml_mapping(self, tmp_path):
        _path = tmp_path / "services.yaml"
        _path.write_text(
            f"node:\n  auth:\n    tokens:\n      mcphost: {{token: {_SECRET}, delegate: true}}\n"
            f"      webhost: {_SECRET}x\n",
            encoding="utf-8",
        )
        _t = ServicesSetting.from_yaml(_path).node.auth.tokens
        assert [(x.name, x.delegate) for x in _t] == [("mcphost", True), ("webhost", False)]
        assert _t[1].token.get_secret_value() == _SECRET + "x"

    def test_from_yaml_list(self):
        _a = AuthSetting(tokens=[{"name": "a", "token": _SECRET, "description": "d"}])
        assert (_a.tokens[0].name, _a.tokens[0].description) == ("a", "d")

    def test_token_defaults(self):
        _t = TokenSetting(name="a", token=_SECRET)
        assert (_t.description, _t.delegate) == ("", False)

    def test_secret_is_hidden(self):
        _t = TokenSetting(name="a", token=_SECRET)
        assert _SECRET not in repr(_t)
        assert _SECRET not in str(_t.export())

    @pytest.mark.parametrize("name", ["", "A", "a_b", "-a", "a b", "a.b", "a" * 33, "a\n"])
    def test_invalid_token_name_raises(self, name):
        with pytest.raises(ValidationError):
            TokenSetting(name=name, token=_SECRET)

    def test_short_secret_raises(self):
        with pytest.raises(ValidationError, match="at least 32"):
            TokenSetting(name="a", token="short")

    def test_secret_is_required(self):
        with pytest.raises(ValidationError):
            TokenSetting(name="a")

    def test_duplicate_token_names_raise(self):
        with pytest.raises(ValidationError, match="duplicate"):
            AuthSetting(tokens=[{"name": "a", "token": _SECRET}, {"name": "a", "token": _SECRET + "x"}])

    def test_old_masterfile_is_rejected(self):
        with pytest.raises(ValidationError, match="masterfile is gone"):
            AuthSetting(masterfile="../k")


class TestPublicHosts:
    def test_default_is_empty(self):
        assert McpHostServiceSetting().public_hosts == []

    def test_from_yaml(self, tmp_path):
        _path = tmp_path / "services.yaml"
        _path.write_text(
            "mcphost:\n  public_hosts:\n    - WWW.Example.com\n    - mcp.example.com:8443\n", encoding="utf-8"
        )
        assert ServicesSetting.from_yaml(_path).mcphost.public_hosts == ["www.example.com", "mcp.example.com:8443"]

    def test_duplicates_are_dropped(self):
        assert McpHostServiceSetting(public_hosts=["a.com", "A.com"]).public_hosts == ["a.com"]

    @pytest.mark.parametrize(
        "host",
        [
            "",
            "*",
            "*.example.com",
            "https://a.com",
            "a.com/mcp",
            "a.com:",
            "a.com:123456",
            "a b.com",
            "a.com\nb.com",
            "-a.com",
        ],
    )
    def test_invalid_host_raises(self, host):
        with pytest.raises(ValidationError, match="public_hosts"):
            McpHostServiceSetting(public_hosts=[host])


class TestNodeEndpointToken:
    def test_token_defaults_to_none(self):
        assert NodeEndpointSetting(name="snt", endpoint="http://a").token is None

    def test_token_from_yaml(self, tmp_path):
        _path = tmp_path / "services.yaml"
        _path.write_text(
            "mcphost:\n  nodes:\n    - name: snt\n      endpoint: http://127.0.0.1:8800\n      token: abc123\n",
            encoding="utf-8",
        )
        _node = ServicesSetting.from_yaml(_path).mcphost.nodes[0]
        assert _node.token.get_secret_value() == "abc123"

    def test_token_is_hidden(self):
        _s = McpHostServiceSetting(nodes=[{"name": "snt", "endpoint": "http://a", "token": "abc123"}])
        assert "abc123" not in repr(_s)
        assert "abc123" not in _s.describe()
        assert "abc123" not in str(_s.export())


_SECRET = "s" * 40


class TestNodeSecret:
    def _node_tokens(self, **extra):
        _node = NodeServiceSetting(secret=_SECRET, **extra)
        return {t.name: t for t in _node.auth.tokens}

    def test_node_gets_a_token_per_host(self):
        _t = self._node_tokens()
        assert set(_t) == {"mcphost", "webhost"}
        assert _t["mcphost"].delegate is True
        assert _t["webhost"].delegate is False
        assert _t["mcphost"].token != _t["webhost"].token

    def test_host_derives_the_token_the_node_accepts(self):
        _t = self._node_tokens()
        for _cls, _name in ((McpHostServiceSetting, "mcphost"), (WebHostServiceSetting, "webhost")):
            _host = _cls(nodes=[{"name": "snt", "endpoint": "http://a", "secret": _SECRET}])
            assert _host.nodes[0].token == _t[_name].token

    def test_another_secret_gives_other_tokens(self):
        _host = McpHostServiceSetting(nodes=[{"name": "snt", "endpoint": "http://a", "secret": "t" * 40}])
        assert _host.nodes[0].token != self._node_tokens()["mcphost"].token

    def test_explicit_entry_and_token_win(self):
        _t = self._node_tokens(auth={"tokens": {"mcphost": "m" * 32}})
        assert _t["mcphost"].token.get_secret_value() == "m" * 32
        assert _t["mcphost"].delegate is False
        _host = McpHostServiceSetting(nodes=[{"name": "snt", "endpoint": "http://a", "secret": _SECRET, "token": "x"}])
        assert _host.nodes[0].token.get_secret_value() == "x"

    def test_short_secret_raises(self):
        with pytest.raises(ValidationError):
            NodeServiceSetting(secret="short")
        with pytest.raises(ValidationError):
            NodeEndpointSetting(name="snt", endpoint="http://a", secret="short")

    def test_secret_is_hidden(self):
        _s = ServicesSetting.from_dict(
            {
                "node": {"secret": _SECRET},
                "mcphost": {"nodes": [{"name": "snt", "endpoint": "http://a", "secret": _SECRET}]},
            }
        )
        assert _SECRET not in repr(_s)
        assert _SECRET not in str(_s.export())


class TestServicesSetting:
    def test_defaults(self):
        _s = ServicesSetting()
        assert _s.node.port == 8800
        assert _s.mcphost.nodes[0].endpoint == "http://127.0.0.1:8800"
        assert _s.webhost.nodes[0].endpoint == "http://127.0.0.1:8800"

    def test_from_dict_partial(self):
        _s = ServicesSetting.from_dict({"webhost": {"enabled": False}})
        assert _s.webhost.enabled is False
        assert _s.mcphost.enabled is True

    def test_from_yaml_with_nodes(self, tmp_path):
        _path = tmp_path / "services.yaml"
        _path.write_text(
            "mcphost:\n  nodes:\n    - name: snt\n      endpoint: http://127.0.0.1:8800\n",
            encoding="utf-8",
        )
        _s = ServicesSetting.from_yaml(_path)
        assert _s.mcphost.nodes[0].name == "snt"

    def test_export_roundtrip(self):
        _s = ServicesSetting()
        assert ServicesSetting.from_dict(_s.export()) == _s


_AUD_MCP = "a" * 32
_AUD_WEB = "b" * 32
_SHARED = {
    "team_domain": "team.cloudflareaccess.com",
    "users": {"alice": "Alice@Example.com", "bob": "bob@example.com"},
}


class TestSharedAccess:
    def test_audience_builds_access_for_each_host(self):
        _s = ServicesSetting.from_dict(
            {
                "access": _SHARED,
                "mcphost": {"audience": _AUD_MCP},
                "webhost": {"audience": _AUD_WEB},
            }
        )
        assert _s.mcphost.access.audience == _AUD_MCP
        assert _s.webhost.access.audience == _AUD_WEB
        assert _s.mcphost.access.team_domain == "team.cloudflareaccess.com"
        assert [(u.name, u.email) for u in _s.webhost.access.users] == [
            ("alice", "alice@example.com"),
            ("bob", "bob@example.com"),
        ]

    def test_host_without_audience_has_no_access(self):
        _s = ServicesSetting.from_dict({"access": _SHARED, "mcphost": {"audience": _AUD_MCP}})
        assert _s.webhost.access is None

    def test_audience_without_shared_access_is_rejected(self):
        with pytest.raises(ValueError, match="audience needs the top-level access"):
            ServicesSetting.from_dict({"mcphost": {"audience": _AUD_MCP}})

    def test_audience_and_a_different_access_is_rejected(self):
        _other = {
            "team_domain": "other.cloudflareaccess.com",
            "audience": _AUD_WEB,
            "users": [{"email": "x@example.com", "name": "x"}],
        }
        with pytest.raises(ValueError, match="either audience or access"):
            ServicesSetting.from_dict({"access": _SHARED, "mcphost": {"audience": _AUD_MCP, "access": _other}})

    def test_bad_user_name_is_rejected(self):
        _bad = {"team_domain": "team.cloudflareaccess.com", "users": {"Not Valid": "a@example.com"}}
        with pytest.raises(ValueError):
            ServicesSetting.from_dict({"access": _bad, "mcphost": {"audience": _AUD_MCP}})

    def test_another_provider_is_shared_the_same_way(self):
        _other = {
            "issuer": "https://login.example.com/",
            "jwks_url": "https://login.example.com/jwks",
            "users": {"a": "a@example.com"},
        }
        _s = ServicesSetting.from_dict({"access": _other, "mcphost": {"audience": _AUD_MCP}})
        assert _s.mcphost.access.issuer == "https://login.example.com/"
        assert _s.mcphost.access.jwks_url == "https://login.example.com/jwks"

    def test_export_roundtrip(self):
        _s = ServicesSetting.from_dict({"access": _SHARED, "webhost": {"audience": _AUD_WEB}})
        assert ServicesSetting.from_dict(_s.export()) == _s
