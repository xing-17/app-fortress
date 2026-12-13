from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from app.service._common.tests._assertions import make_key, mint
from app.service.webhost.service.service import WebHostService

from .conftest import BASE, HTML, JSON, LOCAL, REMOTE, make_setting


class TestLoopback:
    def test_a_page_opens_without_a_login(self, web):
        assert web.get("/", headers=HTML).status_code == 200

    def test_the_person_is_local(self, web):
        assert "local" in web.get("/", headers=HTML).text

    def test_there_is_no_login_page(self, web):
        assert web.get("/login", headers=HTML).status_code == 404

    def test_a_connection_from_afar_is_refused(self, remote):
        _res = remote.get("/", headers=HTML)
        assert _res.status_code == 401
        assert _res.json() == {"error": "unauthorized"}

    def test_a_call_from_afar_is_refused(self, remote):
        assert remote.get("/n/centre/d/src/alpha/runs/run_1", headers=JSON).status_code == 401

    @pytest.mark.parametrize("header", ["CF-Connecting-IP", "CF-Ray", "X-Forwarded-For", "Forwarded"])
    def test_a_proxy_header_means_it_is_not_local(self, web, header):
        # A tunnel connects from loopback too
        assert web.get("/", headers={**HTML, header: "198.51.100.7"}).status_code == 401

    def test_a_public_host_over_a_loopback_connection_is_not_local(self, log, fake):
        _service = WebHostService(make_setting(public_hosts=["console.example.org"]), clients={"centre": fake})
        _service.start()
        with TestClient(_service.asgi_app(), base_url="http://console.example.org", client=LOCAL) as _web:
            assert _web.get("/").status_code == 401
        _service.stop()

    def test_the_refusal_is_logged(self, remote, log):
        remote.get("/", headers=HTML)
        assert log.warning.call_args.kwargs["metadata"]["reason"] == "missing"


class TestGuards:
    def test_foreign_host_is_refused(self, web):
        assert web.get("/", headers={"Host": "evil.example.org"}).status_code == 421

    def test_public_host_is_allowed(self, log, fake):
        _service = WebHostService(make_setting(public_hosts=["console.example.org"]), clients={"centre": fake})
        _service.start()
        with TestClient(_service.asgi_app(), base_url="http://console.example.org", client=REMOTE) as _web:
            # Refused for lack of an identity, not for its Host
            assert _web.get("/").status_code == 401
        _service.stop()

    def test_cross_origin_post_is_refused(self, web):
        _res = web.post("/n/centre/query", json={"sql": "SELECT 1"}, headers={"Origin": "http://evil.example.org"})
        assert _res.status_code == 403

    def test_same_origin_post_is_allowed(self, web):
        _res = web.post("/n/centre/query", json={"sql": "SELECT 1"}, headers={"Origin": "http://127.0.0.1:8802"})
        assert _res.status_code == 200

    def test_security_headers(self, web):
        _res = web.get("/")
        assert "default-src 'self'" in _res.headers["content-security-policy"]
        assert _res.headers["x-content-type-options"] == "nosniff"
        assert _res.headers["cache-control"] == "no-store"

    def test_static_is_public_and_cacheable(self, remote):
        _res = remote.get("/static/app.css")
        assert _res.status_code == 200
        assert "cache-control" not in _res.headers or "no-store" not in _res.headers["cache-control"]


class TestAccess:
    def test_valid_assertion_signs_in(self, behind_access, signing_key):
        _res = behind_access.get("/", headers={**HTML, "Cf-Access-Jwt-Assertion": mint(signing_key)})
        assert _res.status_code == 200
        assert "me" in _res.text

    def test_stranger_is_rejected(self, behind_access, signing_key):
        _headers = {**HTML, "Cf-Access-Jwt-Assertion": mint(signing_key, email="stranger@example.com")}
        assert behind_access.get("/", headers=_headers).status_code == 401

    def test_bad_signature_is_rejected(self, behind_access):
        _headers = {**HTML, "Cf-Access-Jwt-Assertion": mint(make_key())}
        assert behind_access.get("/", headers=_headers).status_code == 401

    def test_without_assertion_a_connection_from_afar_is_refused(self, behind_access):
        assert behind_access.get("/", headers=HTML).status_code == 401

    def test_a_bad_assertion_is_not_rescued_by_being_local(self, log, fake, access_setting, signing_key):
        from app.service._common.oidc import OidcAuth
        from app.service._common.tests._assertions import StaticKeys

        _service = WebHostService(
            make_setting(access=access_setting),
            clients={"centre": fake},
            access=OidcAuth(access_setting, keys=StaticKeys(signing_key)),
        )
        _service.start()
        with TestClient(_service.asgi_app(), base_url=BASE, client=LOCAL) as _web:
            assert _web.get("/", headers={"Cf-Access-Jwt-Assertion": mint(make_key())}).status_code == 401
            assert _web.get("/").status_code == 200
        _service.stop()


class TestService:
    def test_asgi_app_needs_a_running_service(self, log):
        with pytest.raises(RuntimeError, match="not running"):
            WebHostService(make_setting()).asgi_app()

    def test_unknown_injected_client_raises(self, log, fake):
        with pytest.raises(ValueError, match="not in the setting"):
            WebHostService(make_setting(), clients={"other": fake})

    def test_start_does_not_need_the_nodes(self, log):
        _service = WebHostService(make_setting())
        _service.start()
        assert _service.is_running
        _service.stop()

    def test_stop_closes_only_its_own_clients(self, log, fake):
        _service = WebHostService(make_setting(), clients={"centre": fake})
        _service.start()
        _service.stop()
        assert fake.closed is False
