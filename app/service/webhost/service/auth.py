from __future__ import annotations

import secrets
import threading
import time
from typing import TYPE_CHECKING
from urllib.parse import quote, urlsplit

from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.internal.logstream import LogStream
from app.service._common.auth import Principal
from app.service._common.http import (
    AccessAuthenticator,
    Authenticator,
    AuthMiddleware,
    JsonResponse,
)

if TYPE_CHECKING:
    from app.service._common.access import AccessAuth

COOKIE_NAME = "fortress_session"
SESSION_TTL_SECONDS = 12 * 3600

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def safe_next(value: str | None) -> str:
    """
    A path on this host to go to after login
    anything else (another host, a scheme) is dropped
    """
    if not value:
        return "/"
    if not value.startswith("/"):
        return "/"
    if value.startswith(("//", "/\\")):
        return "/"
    return value


class SessionStore:
    """
    Browser sessions kept in memory, the cookie holds only a random id

    A restart signs everybody out, and `drop` signs one out at once.

    Args:
    ----------
        ttl_seconds (float):
            Lifetime of a session
        max_sessions (int):
            Cap of live sessions, the oldest is dropped over it

    Methods:
    ----------
        create(principal) -> str:
            Open a session, returns its id
        get(sid) -> Principal | None:
            The principal of a live session
        drop(sid) -> None:
            Close a session

    """

    def __init__(
        self,
        ttl_seconds: float = SESSION_TTL_SECONDS,
        max_sessions: int = 256,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_sessions
        self._items: dict[str, tuple[Principal, float]] = {}
        self._lock = threading.Lock()

    def create(
        self,
        principal: Principal,
    ) -> str:
        # Clean up expired sessions and enforce max session limit
        _sid: str = secrets.token_urlsafe(32)
        _now: float = time.monotonic()
        with self._lock:
            _new: dict[str, tuple[Principal, float]] = {}
            for _k, _v in self._items.items():
                if _v[1] > _now:
                    _new[_k] = _v
            self._items = _new
            while len(self._items) >= self._max:
                self._items.pop(next(iter(self._items)))
            self._items[_sid] = (principal, _now + self._ttl)
        return _sid

    def get(
        self,
        sid: str | None,
    ) -> Principal | None:
        if not sid:
            return None
        with self._lock:
            _item = self._items.get(sid)
            if _item is None:
                return None
            if _item[1] <= time.monotonic():
                del self._items[sid]
                return None
            return _item[0]

    def drop(
        self,
        sid: str | None,
    ) -> None:
        if sid:
            with self._lock:
                self._items.pop(sid, None)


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


class SessionAuthenticator:
    """The session opened by the login page, in the session cookie"""

    via = "session"

    def __init__(self, sessions: SessionStore) -> None:
        self._sessions = sessions

    async def authenticate(self, request: Request) -> Principal | None:
        return self._sessions.get(request.cookies.get(COOKIE_NAME))


def _deny(request: Request) -> Response:
    _wants_page: bool = request.method in ("GET", "HEAD") and "text/html" in request.headers.get("accept", "")
    if not _wants_page:
        return JsonResponse({"error": "unauthorized"}, status_code=401)
    _target: str = request.url.path
    if request.url.query:
        _target += "?" + request.url.query
    return RedirectResponse(f"/login?next={quote(_target, safe='')}", status_code=303)


class WebAuthMiddleware:
    """
    Sign people in for the web console, put the `Principal` in `request.state.principal`

    A person is identified by, in this order: the Cloudflare Access assertion (when `access` is set
    and the header is there, a bad one is rejected and never falls back), else the session cookie
    opened by the login page. Anything else is sent to `/login` (a page) or answered 401 (a call).

    The `Host` must be loopback or one of `public_hosts`, and a request that changes something must not
    come from another origin.

    Args:
    ----------
        app (ASGIApp):
            Wrapped application
        sessions (SessionStore):
            Sessions opened by the login page
        log (LogStream):
            Audit log
        public_hosts (frozenset[str]):
            Host names (optionally with port) browsers reach this host by, besides loopback
        access (AccessAuth | None):
            Verifier of the Cloudflare Access assertion, None ignores the header

    """

    def __init__(
        self,
        app: ASGIApp,
        sessions: SessionStore,
        log: LogStream,
        public_hosts: frozenset[str] = frozenset(),
        access: AccessAuth | None = None,
    ) -> None:
        _chain: list[Authenticator] = []
        if access is not None:
            _chain.append(AccessAuthenticator(access))
        _chain.append(SessionAuthenticator(sessions))
        self._app = AuthMiddleware(
            app,
            _chain,
            log,
            public_paths=frozenset({"/login"}),
            public_prefixes=("/static/",),
            delegation=False,
            unauthenticated=_deny,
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
