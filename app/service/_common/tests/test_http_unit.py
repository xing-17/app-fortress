from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.internal.logstream import LogStream
from app.service._common.auth import AuthError, Principal
from app.service._common.http import AuthMiddleware


class Header:
    """Authenticator that reads one header, a `bad` value is a bad credential"""

    def __init__(self, via: str, header: str, delegate: bool = False) -> None:
        self.via = via
        self._header = header
        self._delegate = delegate
        self.calls = 0

    async def authenticate(self, request):
        self.calls += 1
        _value = request.headers.get(self._header)
        if _value is None:
            return None
        if _value == "bad":
            raise AuthError("mismatch")
        return Principal(name=_value, delegate=self._delegate)


async def _open(request):
    return PlainTextResponse("open")


async def _who(request):
    return PlainTextResponse(f"{request.state.principal.name}|{request.state.via}")


def _client(chain, **kwargs):
    _log = MagicMock(spec=LogStream)
    _app = Starlette(routes=[Route("/x", _who), Route("/health", _open), Route("/static/a", _open)])
    _app.add_middleware(AuthMiddleware, chain=chain, log=_log, **kwargs)
    return TestClient(_app), _log


class TestChain:
    def test_first_authenticator_that_finds_a_credential_decides(self):
        _a, _b = Header("a", "x-a"), Header("b", "x-b")
        _c, _ = _client([_a, _b])
        assert _c.get("/x", headers={"x-a": "ann", "x-b": "bob"}).text == "ann|a"
        assert _b.calls == 0

    def test_none_falls_through_to_the_next(self):
        _c, _ = _client([Header("a", "x-a"), Header("b", "x-b")])
        assert _c.get("/x", headers={"x-b": "bob"}).text == "bob|b"

    def test_a_bad_credential_never_falls_back(self):
        _b = Header("b", "x-b")
        _c, _log = _client([Header("a", "x-a"), _b])
        _res = _c.get("/x", headers={"x-a": "bad", "x-b": "bob"})
        assert _res.status_code == 401
        assert _b.calls == 0
        assert _log.warning.call_args.kwargs["metadata"]["reason"] == "mismatch"

    def test_no_credential_is_missing(self):
        _c, _log = _client([Header("a", "x-a")])
        _res = _c.get("/x")
        assert (_res.status_code, _res.json(), _res.headers["www-authenticate"]) == (
            401,
            {"error": "unauthorized"},
            "Bearer",
        )
        assert _log.warning.call_args.kwargs["metadata"]["reason"] == "missing"

    def test_log_message_starts_with_the_label(self):
        _c, _log = _client([Header("a", "x-a")], label="web auth")
        _c.get("/x")
        assert _log.warning.call_args.args[0].startswith("web auth rejected")

    def test_unauthenticated_answer_replaces_the_401(self):
        _c, _log = _client(
            [Header("a", "x-a")],
            unauthenticated=lambda request: PlainTextResponse("go away", status_code=418),
        )
        assert _c.get("/x").status_code == 418
        _log.warning.assert_not_called()

    def test_public_paths_and_prefixes_skip_authentication(self):
        _a = Header("a", "x-a")
        _c, _ = _client([_a], public_prefixes=("/static/",))
        assert _c.get("/health", headers={"x-a": "bad"}).text == "open"
        assert _c.get("/static/a", headers={"x-a": "bad"}).text == "open"
        assert _a.calls == 0


class TestDelegation:
    def test_a_delegating_principal_may_name_a_caller(self):
        _c, _ = _client([Header("a", "x-a", delegate=True)])
        assert _c.get("/x", headers={"x-a": "host", "X-Fortress-Caller": "phone"}).text == "host:phone|a"

    def test_the_delegated_principal_does_not_delegate_again(self):
        _c, _ = _client([Header("a", "x-a", delegate=True)])
        _res = _c.get("/x", headers={"x-a": "host", "X-Fortress-Caller": "phone"})
        assert _res.status_code == 200

    @pytest.mark.parametrize("caller", ["Bad Name", "-x", "a" * 33, ""])
    def test_a_malformed_caller_is_rejected(self, caller):
        _c, _log = _client([Header("a", "x-a", delegate=True)])
        assert _c.get("/x", headers={"x-a": "host", "X-Fortress-Caller": caller}).status_code == 401
        assert _log.warning.call_args.kwargs["metadata"]["reason"] == "malformed caller"

    def test_a_principal_without_delegate_is_rejected(self):
        _c, _log = _client([Header("a", "x-a")])
        assert _c.get("/x", headers={"x-a": "host", "X-Fortress-Caller": "phone"}).status_code == 401
        assert _log.warning.call_args.kwargs["metadata"]["reason"] == "delegation denied"

    def test_the_header_is_ignored_without_delegation(self):
        _c, _ = _client([Header("a", "x-a")], delegation=False)
        assert _c.get("/x", headers={"x-a": "host", "X-Fortress-Caller": "phone"}).text == "host|a"
