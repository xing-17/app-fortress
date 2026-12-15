from __future__ import annotations

import pytest

from app.service._common.auth import (
    AuthError,
    Principal,
    TokenAuth,
)
from app.setting.service import (
    AuthSetting,
    McpHostServiceSetting,
    NodeServiceSetting,
    WebHostServiceSetting,
)

_CHATGPT = "c" * 40
_MAC = "m" * 32


def _setting(tokens=None):
    return AuthSetting(
        tokens=tokens
        if tokens is not None
        else [
            {"name": "chatgpt", "description": "mcp", "token": _CHATGPT},
            {"name": "mac-1", "token": _MAC, "delegate": True},
        ],
    )


@pytest.fixture
def auth():
    return TokenAuth(_setting())


class TestToken:
    def test_returns_the_secret_of_an_entry(self, auth):
        assert auth.token("chatgpt") == _CHATGPT
        assert auth.token("mac-1") == _MAC

    def test_unknown_entry_raises(self, auth):
        with pytest.raises(ValueError, match="unknown token"):
            auth.token("nope")

    def test_setting_is_kept(self):
        _s = _setting()
        assert TokenAuth(_s).setting is _s


class TestDerivedHostTokens:
    def test_node_verifies_the_token_a_host_derives(self):
        _secret = "s" * 40
        _auth = TokenAuth(NodeServiceSetting(secret=_secret).auth)
        _mcp = McpHostServiceSetting(nodes=[{"name": "n", "endpoint": "http://a", "secret": _secret}])
        _web = WebHostServiceSetting(nodes=[{"name": "n", "endpoint": "http://a", "secret": _secret}])
        assert _auth.verify(_mcp.nodes[0].token.get_secret_value()) == Principal(
            name="mcphost", description="derived from the node secret", delegate=True
        )
        assert _auth.verify(_web.nodes[0].token.get_secret_value()).delegate is False

    def test_token_of_another_node_is_rejected(self):
        _auth = TokenAuth(NodeServiceSetting(secret="s" * 40).auth)
        _other = McpHostServiceSetting(nodes=[{"name": "n", "endpoint": "http://a", "secret": "t" * 40}])
        with pytest.raises(AuthError):
            _auth.verify(_other.nodes[0].token.get_secret_value())


class TestVerify:
    def test_principal_of_an_entry(self, auth):
        assert auth.verify(_CHATGPT) == Principal(name="chatgpt", description="mcp")

    def test_delegate_follows_the_entry(self, auth):
        assert auth.verify(_MAC).delegate is True
        assert auth.verify(_CHATGPT).delegate is False

    def test_removed_entry(self):
        _gone = TokenAuth(_setting([{"name": "chatgpt", "token": _CHATGPT}]))
        with pytest.raises(AuthError) as e:
            _gone.verify(_MAC)
        assert e.value.reason == "mismatch"

    def test_rotated_secret_kills_the_old_one(self):
        _new = TokenAuth(_setting([{"name": "chatgpt", "token": "n" * 32}]))
        with pytest.raises(AuthError) as e:
            _new.verify(_CHATGPT)
        assert e.value.reason == "mismatch"

    @pytest.mark.parametrize("raw", [_CHATGPT[:-1], _CHATGPT + "x", "0" * 40, "é" * 40])
    def test_wrong_secret_is_mismatch(self, auth, raw):
        with pytest.raises(AuthError) as e:
            auth.verify(raw)
        assert e.value.reason == "mismatch"

    @pytest.mark.parametrize("raw", ["", None, 123, b"0" * 40])
    def test_malformed_is_rejected(self, auth, raw):
        with pytest.raises(AuthError) as e:
            auth.verify(raw)
        assert e.value.reason == "malformed"

    def test_no_entries_rejects_everything(self):
        with pytest.raises(AuthError) as e:
            TokenAuth(_setting([])).verify(_CHATGPT)
        assert e.value.reason == "mismatch"

    def test_error_message_is_uniform(self, auth):
        _msgs = set()
        for _raw in ["junk", "0" * 64, "", _CHATGPT[:-1]]:
            with pytest.raises(AuthError) as e:
                auth.verify(_raw)
            _msgs.add(str(e.value))
        assert _msgs == {"invalid token"}

    def test_repr_does_not_leak_secrets(self, auth):
        assert _CHATGPT not in repr(auth)
        assert _CHATGPT not in repr(auth.setting)


class TestCli:
    def test_new_prints_a_usable_token(self, capsys):
        from app.cline import _auth_new

        assert _auth_new(None) == 0
        _token = capsys.readouterr().out.strip()
        assert len(_token) >= 32
        assert AuthSetting(tokens={"a": _token}).tokens[0].name == "a"

    def test_new_is_random(self, capsys):
        from app.cline import _auth_new

        _auth_new(None)
        _auth_new(None)
        _first, _second = capsys.readouterr().out.split()
        assert _first != _second

    def test_start_refuses_to_run_as_root(self, monkeypatch, capsys):
        import os

        from app.cline import _start

        monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
        assert _start(None) == 1
        assert "root" in capsys.readouterr().err
