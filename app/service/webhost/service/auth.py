from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.internal.logstream import LogStream
from app.service._common.auth import Principal
from app.service._common.http import (
    Authenticator,
    AuthMiddleware,
    OidcAuthenticator,
)

if TYPE_CHECKING:
    from app.service._common.oidc import OidcAuth

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class SecurityHeadersMiddleware:
    """
    Headers for a console that loads nothing from outside.

    Header must not be framed or cached

    """

    _HEADERS: tuple[tuple[bytes, bytes], ...] = (
        (
            b"content-security-policy",
            b"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        ),
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"same-origin"),
        (b"cache-control", b"no-store"),
    )

    def __init__(
        self,
        app: ASGIApp,
    ) -> None:
        self._app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        _static: bool = scope.get("path", "").startswith("/static/")

        async def _send(message: Message) -> None:
            if message["type"] == "http.response.start":
                _headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                _present: set[bytes] = {k.lower() for k, _ in _headers}
                for _key, _value in self._HEADERS:
                    # Static files may be cached by the browser
                    if _static and _key == b"cache-control":
                        continue
                    if _key not in _present:
                        _headers.append((_key, _value))
                message = {**message, "headers": _headers}
            await send(message)

        await self._app(scope, receive, _send)


class LoopbackAuthenticator:
    """
    A person at this machine, no login: the connection and the `Host` are both loopback

    A tunnel connects from loopback too, so a request that carries a proxy header is never local, and
    through a tunnel the `Host` is the public name anyway.
    """

    via = "loopback"
    _PROXY_HEADERS = ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "forwarded")

    async def authenticate(self, request: Request) -> Principal | None:
        _client = request.scope.get("client")
        if _client is None or _client[0] not in _LOOPBACK_HOSTS:
            return None
        if urlsplit(f"//{request.headers.get('host', '')}").hostname not in _LOOPBACK_HOSTS:
            return None
        if any(_name in request.headers for _name in self._PROXY_HEADERS):
            return None
        return Principal(name="local", description="loopback")


class WebAuthMiddleware:
    """
    Sign people in for the web console, put the `Principal` in `request.state.principal`

    A person is identified by, in this order: the Cloudflare Access assertion (when `access` is set
    and the header is there, a bad one is rejected and never falls back), else being at this machine
    (loopback, no login). Anything else is answered 401.

    The `Host` must be loopback or one of `public_hosts`, and a request that changes something must not
    come from another origin.

    Args:
    ----------
        app (ASGIApp):
            Wrapped application
        log (LogStream):
            Audit log
        public_hosts (frozenset[str]):
            Host names (optionally with port) browsers reach this host by, besides loopback
        access (OidcAuth | None):
            Verifier of the Cloudflare Access assertion, None ignores the header

    """

    def __init__(
        self,
        app: ASGIApp,
        log: LogStream,
        public_hosts: frozenset[str] = frozenset(),
        access: OidcAuth | None = None,
    ) -> None:
        _chain: list[Authenticator] = []
        if access is not None:
            _chain.append(OidcAuthenticator(access))
        _chain.append(LoopbackAuthenticator())
        self._app = AuthMiddleware(
            app,
            _chain,
            log,
            public_prefixes=("/static/",),
            delegation=False,
            label="web auth",
        )
        self._public_hosts = public_hosts

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        _refused: Response | None = self._refuse(Request(scope))
        if _refused is not None:
            await _refused(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _refuse(
        self,
        request: Request,
    ) -> Response | None:
        _host: str = request.headers.get("host", "").lower()
        _name: str = urlsplit(f"//{_host}").hostname or ""
        if _host not in self._public_hosts and _name not in self._public_hosts and _name not in _LOOPBACK_HOSTS:
            return PlainTextResponse("misdirected request", status_code=421)

        if request.method not in _SAFE_METHODS:
            _origin: str | None = request.headers.get("origin")
            if _origin is not None and urlsplit(_origin).netloc.lower() != _host:
                return PlainTextResponse("cross-origin request refused", status_code=403)
        return None
