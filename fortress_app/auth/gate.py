from __future__ import annotations

import logging
from typing import ClassVar
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fortress_app.auth.access import AccessAuth
from fortress_app.auth.auth import NodeAuthError, NodePrincipal


class AccessGate:
    """
    Every request needs a valid Access assertion, used in front of MCP.

    Args:
    ----------
        app (ASGIApp):
            Wrapped application.
        access (AccessAuth):
            Verifier.
        logger (logging.Logger):
            Where rejections are reported.

    """

    # ---------- Instance variables ----------
    _app: ASGIApp
    _access: AccessAuth | None
    _logger: logging.Logger

    def __init__(
        self,
        app: ASGIApp,
        access: AccessAuth | None,
        logger: logging.Logger,
    ) -> None:
        self._app = app
        self._access = access
        self._logger = logger

    # ---------- Public methods ----------
    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        _request: Request = Request(scope)
        try:
            _principal: NodePrincipal = await self._identify(_request)
        except NodeAuthError as e:
            self._logger.warning(
                f"request rejected: {e.reason}",
                extra={"metadata": {"path": scope.get("path")}},
            )
            await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
            return
        scope.setdefault("state", {})["principal"] = _principal
        await self._app(scope, receive, send)

    # ---------- Private methods ----------
    async def _identify(
        self,
        request: Request,
    ) -> NodePrincipal:
        if self._access is None:
            raise NodeAuthError("no access configured")
        # Fetching the signing keys blocks
        return await run_in_threadpool(self._access.verify, request.headers.get(AccessAuth.header))


class WebGate(AccessGate):
    """
    In front of the web console: an Access assertion, or a browser on this machine without login.

    A bad assertion never falls back to loopback. A tunnel also connects from loopback, so a request with a proxy
    header or a public `Host` is never local. The `Host` must be loopback or public, and a change must not come
    from another origin. Adds headers that keep the pages from being framed or cached.

    Args:
    ----------
        app (ASGIApp):
            Wrapped application.
        access (AccessAuth | None):
            Verifier, None lets loopback in only.
        logger (logging.Logger):
            Where rejections are reported.
        public_hosts (list[str]):
            Host names besides loopback.

    """

    # ---------- Class variables ----------
    _loopback: ClassVar[frozenset[str]] = frozenset({"127.0.0.1", "localhost", "::1"})
    _proxy_headers: ClassVar[tuple[str, ...]] = ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "forwarded")
    _safe_methods: ClassVar[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS"})
    _headers: ClassVar[tuple[tuple[bytes, bytes], ...]] = (
        (
            b"content-security-policy",
            b"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        ),
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"same-origin"),
        (b"cache-control", b"no-store"),
    )

    # ---------- Instance variables ----------
    _public_hosts: frozenset[str]

    def __init__(
        self,
        app: ASGIApp,
        access: AccessAuth | None,
        logger: logging.Logger,
        public_hosts: list[str] | None = None,
    ) -> None:
        super().__init__(
            app,
            access,
            logger,
        )
        self._public_hosts = frozenset(public_hosts or [])

    # ---------- Public methods ----------
    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        _request: Request = Request(scope)
        _refused: Response | None = self._refuse(_request)
        if _refused is not None:
            await _refused(scope, receive, send)
            return
        _static: bool = scope.get("path", "").startswith("/static/")

        async def _send(
            message: Message,
        ) -> None:
            if message["type"] == "http.response.start":
                _extra: list[tuple[bytes, bytes]] = [
                    _h for _h in self._headers if not (_static and _h[0] == b"cache-control")
                ]
                message = {**message, "headers": [*message.get("headers", []), *_extra]}
            await send(message)

        if _static:
            await self._app(scope, receive, _send)
            return
        await super().__call__(
            scope,
            receive,
            _send,
        )

    # ---------- Private methods ----------
    async def _identify(
        self,
        request: Request,
    ) -> NodePrincipal:
        if self._access is not None and AccessAuth.header in request.headers:
            return await super()._identify(request)
        _client = request.scope.get("client")
        _host: str = urlsplit(f"//{request.headers.get('host', '')}").hostname or ""
        if (
            _client is not None
            and _client[0] in self._loopback
            and _host in self._loopback
            and not any(_h in request.headers for _h in self._proxy_headers)
        ):
            return NodePrincipal(name="local")
        raise NodeAuthError("missing access assertion")

    def _refuse(
        self,
        request: Request,
    ) -> Response | None:
        _host: str = request.headers.get("host", "").lower()
        _name: str = urlsplit(f"//{_host}").hostname or ""
        if _host not in self._public_hosts and _name not in self._public_hosts and _name not in self._loopback:
            return PlainTextResponse("misdirected request", status_code=421)
        if request.method not in self._safe_methods:
            _origin: str | None = request.headers.get("origin")
            if _origin is not None and urlsplit(_origin).netloc.lower() != _host:
                return PlainTextResponse("cross-origin request refused", status_code=403)
        return None
