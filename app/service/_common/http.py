from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Protocol

from pydantic_core import to_json
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.internal.logstream import LogStream
from app.service._common.auth import AuthError, Principal, TokenAuth

if TYPE_CHECKING:
    # Not imported at runtime, the node does not need PyJWT
    from app.service._common.oidc import OidcAuth

_PUBLIC_PATHS = frozenset({"/health"})
_CALLER_HEADER = "x-fortress-caller"
_ASSERTION_HEADER = "cf-access-jwt-assertion"
RESOURCE_METADATA_PATH = "/.well-known/oauth-protected-resource"

# Same shape as a token name,
# delegated caller cannot smuggle in odd characters
_CALLER_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}\Z")

# Three base64url segments, a static token (hex) is never one
_JWT_PATTERN = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\Z")


class JsonResponse(Response):
    """
    JSON response serialized by pydantic, so datetime, Decimal and models are handled and
    NaN/Infinity (valid in a query result, not in JSON) become null

    """

    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        _res: bytes = to_json(
            content,
            inf_nan_mode="null",
            bytes_mode="base64",
        )
        return _res


class Authenticator(Protocol):
    """
    One way to prove who the caller is

    `authenticate` returns the `Principal` when the request carries this kind of credential, `None`
    when it does not (the next authenticator is tried), and raises `AuthError` when it does but the
    credential is bad (the request is rejected, no later authenticator is tried).

    Attributes:
    ----------
        via (str):
            Name of the way, put in `request.state.via`

    """

    via: str

    async def authenticate(self, request: Request) -> Principal | None: ...


class OidcAuthenticator:
    """
    The JWT of the OIDC provider: the Cloudflare Access assertion in `Cf-Access-Jwt-Assertion`, else a
    token that looks like a JWT in `Authorization: Bearer` (an access token of another provider)

    A bearer value that is not JWT-shaped is left to the next authenticator, a JWT-shaped one that
    fails verification is rejected and never tried as a static token.
    """

    via = "access"

    def __init__(self, access: OidcAuth) -> None:
        self._access = access

    async def authenticate(self, request: Request) -> Principal | None:
        _assertion: str | None = request.headers.get(_ASSERTION_HEADER)
        if _assertion is None:
            _assertion = self._bearer_jwt(request)
        if _assertion is None:
            return None
        # Fetching the signing keys is a blocking call
        _principal: Principal = await run_in_threadpool(self._access.verify, _assertion)
        return _principal

    @staticmethod
    def _bearer_jwt(request: Request) -> str | None:
        _scheme, _, _token = request.headers.get("authorization", "").partition(" ")
        _token = _token.strip()
        if _scheme.lower() == "bearer" and _JWT_PATTERN.match(_token):
            return _token
        return None


class BearerAuthenticator:
    """A token of `TokenAuth` in `Authorization: Bearer <token>`"""

    via = "bearer"

    def __init__(self, auth: TokenAuth) -> None:
        self._auth = auth

    async def authenticate(self, request: Request) -> Principal | None:
        _raw: str | None = request.headers.get("authorization")
        if _raw is None:
            return None
        _scheme, _, _token = _raw.partition(" ")
        if _scheme.lower() != "bearer":
            raise AuthError("malformed")
        return self._auth.verify(_token.strip())


def _unauthorized(challenge: str) -> Response:
    return JsonResponse(
        content={"error": "unauthorized"},
        status_code=401,
        headers={"WWW-Authenticate": challenge},
    )


class AuthMiddleware:
    """
    Reject requests without a valid credential, put the `Principal` in `request.state.principal`
    and the name of the way in `request.state.via`

    The `chain` is tried in order and the first authenticator that finds its credential decides. A
    bad credential is rejected and never falls back to the next one, so a forged Access assertion
    cannot be answered with a bearer token.

    With `delegation`, a token with `delegate` may name the caller it acts for in `X-Fortress-Caller`,
    the principal is then `<token>:<caller>`. Any other principal sending that header is rejected.

    The response never says why a request was rejected, `AuthError.reason` only goes to the log.

    Args:
    ----------
        app (ASGIApp):
            Wrapped application
        chain (Sequence[Authenticator]):
            The ways to authenticate, in the order they are tried
        log (LogStream):
            Audit log
        public_paths (frozenset[str]):
            Paths served without credentials
        public_prefixes (tuple[str, ...]):
            Path prefixes served without credentials
        delegation (bool):
            Whether `X-Fortress-Caller` is honored
        unauthenticated (Callable[[Request], Response] | None):
            Answer to a request without any credential, defaults to `401` with `WWW-Authenticate: Bearer`
        label (str):
            Start of the audit log message
        challenge (str):
            Value of `WWW-Authenticate` on a `401`, `Bearer` or one that points at the OAuth metadata

    """

    def __init__(
        self,
        app: ASGIApp,
        chain: Sequence[Authenticator],
        log: LogStream,
        public_paths: frozenset[str] = _PUBLIC_PATHS,
        public_prefixes: tuple[str, ...] = (),
        delegation: bool = True,
        unauthenticated: Callable[[Request], Response] | None = None,
        label: str = "auth",
        challenge: str = "Bearer",
    ) -> None:
        self._app = app
        self._chain = tuple(chain)
        self._log = log
        self._public_paths = public_paths
        self._public_prefixes = public_prefixes
        self._delegation = delegation
        self._unauthenticated = unauthenticated
        self._label = label
        self._challenge = challenge

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        _path: str = scope.get("path", "")
        if scope["type"] == "lifespan" or _path in self._public_paths or _path.startswith(self._public_prefixes):
            await self._app(scope, receive, send)
            return

        _request = Request(scope)
        try:
            _found: tuple[Principal, str] | None = await self._identify(_request)
            if _found is None:
                if self._unauthenticated is not None:
                    await self._unauthenticated(_request)(scope, receive, send)
                    return
                raise AuthError("missing")
            _principal: Principal = self._delegate(_found[0], _request) if self._delegation else _found[0]
        except AuthError as e:
            _client = scope.get("client")
            self._log.warning(
                f"{self._label} rejected, reason: {e.reason}",
                metadata={
                    "reason": e.reason,
                    "path": _path,
                    "client": _client[0] if _client else "-",
                },
            )
            await _unauthorized(self._challenge)(scope, receive, send)
            return

        _state: dict = scope.setdefault("state", {})
        _state["principal"], _state["via"] = _principal, _found[1]
        await self._app(scope, receive, send)

    async def _identify(
        self,
        request: Request,
    ) -> tuple[Principal, str] | None:
        for _authenticator in self._chain:
            _principal: Principal | None = await _authenticator.authenticate(request)
            if _principal is not None:
                return _principal, _authenticator.via
        return None

    @staticmethod
    def _delegate(
        principal: Principal,
        request: Request,
    ) -> Principal:
        _callers: list[str] = request.headers.getlist(_CALLER_HEADER)
        if not _callers:
            return principal

        if not principal.delegate:
            raise AuthError("delegation denied")
        # The last one wins, as it always did
        _caller: str = _callers[-1]
        if not _CALLER_PATTERN.match(_caller):
            raise AuthError("malformed caller")
        _delegated: Principal = Principal(
            name=f"{principal.name}:{_caller}",
            description=principal.description,
        )
        return _delegated


class BearerAuthMiddleware(AuthMiddleware):
    """
    `AuthMiddleware` for a service that takes bearer tokens, and the Cloudflare Access assertion when
    `access` is set (the assertion is tried first)

    Args:
    ----------
        app (ASGIApp):
            Wrapped application
        auth (TokenAuth):
            Token verifier
        log (LogStream):
            Audit log
        public_paths (frozenset[str]):
            Paths served without a token
        access (OidcAuth | None):
            Verifier of the OIDC JWT (assertion header, or a JWT-shaped bearer token), None ignores both
        resource_metadata_url (str | None):
            Where the OAuth protected resource metadata is served, a `401` points at it and the path
            `RESOURCE_METADATA_PATH` is served without a credential

    """

    def __init__(
        self,
        app: ASGIApp,
        auth: TokenAuth,
        log: LogStream,
        public_paths: frozenset[str] = _PUBLIC_PATHS,
        access: OidcAuth | None = None,
        resource_metadata_url: str | None = None,
    ) -> None:
        _chain: list[Authenticator] = []
        if access is not None:
            _chain.append(OidcAuthenticator(access))
        _chain.append(BearerAuthenticator(auth))
        _discovery: dict = {}
        if resource_metadata_url is not None:
            _discovery = {
                "public_prefixes": (RESOURCE_METADATA_PATH,),
                "challenge": f'Bearer resource_metadata="{resource_metadata_url}"',
            }
        super().__init__(app, _chain, log, public_paths=public_paths, **_discovery)
