from __future__ import annotations

from typing import Any, ClassVar, Protocol

import jwt

from fortress_app.auth.auth import NodeAuthError, NodePrincipal
from fortress_app.setting import AccessSetting


class SigningKeys(Protocol):
    """Where the signing key of a token comes from, `jwt.PyJWKClient` or a stand-in."""

    def get_signing_key_from_jwt(
        self,
        token: str,
    ) -> Any: ...


class AccessAuth:
    """
    Verify the JWT Cloudflare Access signs on every request it lets through (`Cf-Access-Jwt-Assertion`).

    Accepted only when the signature matches a key of the team (RS256), issuer and audience match, it has not
    expired, and its email is one of the users. Keys that cannot be fetched reject the request.

    Args:
    ----------
        setting (AccessSetting):
            Team and users.
        audience (str):
            AUD tag of the Access application.
        keys (SigningKeys | None):
            Source of the keys, default is the team's published keys.

    Methods:
    ----------
        verify(assertion: str | None) -> NodePrincipal:
            Who it is, raises NodeAuthError when rejected.

    """

    # ---------- Class variables ----------
    header: ClassVar[str] = "cf-access-jwt-assertion"
    _key_lifespan_seconds: ClassVar[int] = 3600
    _leeway_seconds: ClassVar[int] = 10
    _fetch_timeout_seconds: ClassVar[int] = 5

    # ---------- Instance variables ----------
    _issuer: str
    _audience: str
    _users: dict[str, str]
    _keys: SigningKeys

    def __init__(
        self,
        setting: AccessSetting,
        audience: str,
        keys: SigningKeys | None = None,
    ) -> None:
        self._issuer = f"https://{setting.team_domain}"
        self._audience = audience
        self._users = {_email.lower(): _name for _name, _email in setting.users.items()}
        self._keys = keys or jwt.PyJWKClient(
            f"{self._issuer}/cdn-cgi/access/certs",
            cache_keys=True,
            lifespan=self._key_lifespan_seconds,
            timeout=self._fetch_timeout_seconds,
        )

    # ---------- Public methods ----------
    def verify(
        self,
        assertion: str | None,
    ) -> NodePrincipal:
        if not assertion:
            raise NodeAuthError("missing access assertion")
        try:
            _claims: dict[str, Any] = jwt.decode(
                assertion,
                self._keys.get_signing_key_from_jwt(assertion).key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway_seconds,
                options={"require": ["exp", "iat", "iss", "aud"]},
            )
        except jwt.PyJWTError as e:
            # The class is enough for the log, a message may quote the token
            raise NodeAuthError(f"access assertion {type(e).__name__}") from None
        _email: Any = _claims.get("email")
        if not isinstance(_email, str):
            raise NodeAuthError("access identity missing")
        _name: str | None = self._users.get(_email.lower())
        if _name is None:
            raise NodeAuthError("access identity not allowed")
        return NodePrincipal(name=_name)
