from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from app.service._common.oidc import OidcAuth
from app.service._common.tests._assertions import (
    AUDIENCE,
    EMAIL,
    TEAM,
    StaticKeys,
    make_key,
    mint,
)
from app.service.mcphost.service.service import McpHostService
from app.setting.service import McpHostServiceSetting

from .fakes import FakeNodeClient
from .test_auth_unit import _HEADERS, _INITIALIZE

_PUBLIC = "https://mcp.example.com"
_ISSUER = f"https://{TEAM}"
_ACCESS = {"team_domain": TEAM, "audience": AUDIENCE, "users": [{"email": EMAIL, "name": "me"}]}


def _setting(**overrides) -> McpHostServiceSetting:
    return McpHostServiceSetting(
        **{
            "nodes": [{"name": "centre", "endpoint": "http://centre:8800", "token": "t0ken"}],
            "public_hosts": ["mcp.example.com"],
            "access": _ACCESS,
            "resource": f"{_PUBLIC}/mcp",
            **overrides,
        }
    )


@pytest.fixture(scope="module")
def signing_key():
    return make_key()


def _client(setting, user_auth, signing_key, with_access: bool = True):
    _access = OidcAuth(setting.access, keys=StaticKeys(signing_key)) if with_access and setting.access else None
    _service = McpHostService(setting, clients={"centre": FakeNodeClient()}, auth=user_auth, access=_access)
    _service.start()
    return _service, TestClient(_service.asgi_app(), base_url=_PUBLIC)


@pytest.fixture
def web(log, user_auth, signing_key):
    _service, _c = _client(_setting(), user_auth, signing_key)
    with _c:
        yield _c
    _service.stop()


class TestResourceMetadata:
    @pytest.mark.parametrize(
        "path", ["/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"]
    )
    def test_it_is_served_without_a_credential(self, web, path):
        _res = web.get(path)
        assert _res.status_code == 200
        assert _res.json() == {
            "resource": f"{_PUBLIC}/mcp",
            "authorization_servers": [_ISSUER],
            "bearer_methods_supported": ["header"],
        }

    def test_a_401_points_at_the_document_of_the_resource_path(self, web):
        _res = web.post("/", json=_INITIALIZE, headers=_HEADERS)
        assert _res.status_code == 401
        _url = f"{_PUBLIC}/.well-known/oauth-protected-resource/mcp"
        assert _res.headers["www-authenticate"] == f'Bearer resource_metadata="{_url}"'

    def test_a_resource_without_a_path_gets_the_plain_document_url(self, log, user_auth, signing_key):
        _service, _c = _client(_setting(resource=_PUBLIC), user_auth, signing_key)
        with _c:
            _res = _c.post("/", json=_INITIALIZE, headers=_HEADERS)
        _service.stop()
        assert (
            _res.headers["www-authenticate"]
            == f'Bearer resource_metadata="{_PUBLIC}/.well-known/oauth-protected-resource"'
        )

    def test_the_issuer_is_kept_as_given(self, log, user_auth, signing_key):
        _s = McpHostServiceSetting(
            nodes=[{"name": "centre", "endpoint": "http://centre:8800", "token": "t0ken"}],
            access={
                "issuer": "https://login.example.com/",
                "jwks_url": "https://login.example.com/jwks.json",
                "audience": AUDIENCE,
                "users": [{"email": EMAIL, "name": "me"}],
            },
            resource=_PUBLIC,
        )
        _service, _c = _client(_s, user_auth, signing_key)
        with _c:
            _res = _c.get("/.well-known/oauth-protected-resource")
        _service.stop()
        assert _res.json()["authorization_servers"] == ["https://login.example.com/"]

    def test_the_mcp_route_still_needs_a_credential(self, web):
        assert web.post("/", json=_INITIALIZE, headers=_HEADERS).status_code == 401

    def test_a_bearer_jwt_opens_a_session(self, web, signing_key):
        _headers = {**_HEADERS, "Authorization": f"Bearer {mint(signing_key)}"}
        assert web.post("/", json=_INITIALIZE, headers=_headers).status_code == 200

    def test_without_a_resource_nothing_is_served_and_the_challenge_is_plain(self, log, user_auth, signing_key):
        _s = McpHostServiceSetting(
            nodes=[{"name": "centre", "endpoint": "http://centre:8800", "token": "t0ken"}],
            access=_ACCESS,
        )
        _service, _c = _client(_s, user_auth, signing_key)
        with _c:
            _doc = _c.get("/.well-known/oauth-protected-resource")
            _res = _c.post("/", json=_INITIALIZE, headers=_HEADERS)
        _service.stop()
        assert _doc.status_code == 401
        assert _res.headers["www-authenticate"] == "Bearer"

    def test_a_resource_without_access_refuses_to_build(self, log, user_auth):
        _s = McpHostServiceSetting(
            nodes=[{"name": "centre", "endpoint": "http://centre:8800", "token": "t0ken"}],
            resource=_PUBLIC,
        )
        _service = McpHostService(_s, clients={"centre": FakeNodeClient()}, auth=user_auth)
        _service.start()
        try:
            with pytest.raises(RuntimeError, match="no authorization server"):
                _service.asgi_app()
        finally:
            _service.stop()


class TestResourceSetting:
    @pytest.mark.parametrize(
        "value",
        [
            "http://mcp.example.com",
            "mcp.example.com",
            "https://",
            "https://mcp.example.com/mcp?x=1",
            "https://mcp.example.com/#a",
        ],
    )
    def test_an_unusable_resource_raises(self, value):
        with pytest.raises(ValueError, match="resource"):
            McpHostServiceSetting(resource=value)

    def test_the_resource_is_kept_as_given(self):
        assert McpHostServiceSetting(resource=f"{_PUBLIC}/mcp/").resource == f"{_PUBLIC}/mcp/"

    def test_it_defaults_to_none(self):
        assert McpHostServiceSetting().resource is None
