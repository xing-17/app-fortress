from __future__ import annotations

import hashlib
import hmac

from pydantic import ConfigDict, Field

from app.internal.abstract.domain import IAbstractDomain
from app.setting.service import AuthSetting, TokenSetting


class AuthError(Exception):
    """
    Token rejected, the message is the same for every cause so a caller learns nothing from it

    Attributes:
    ----------
        reason (str):
            Why it was rejected, for the audit log only: malformed, mismatch

    """

    def __init__(
        self,
        reason: str,
    ) -> None:
        super().__init__("invalid token")
        self.reason = reason


class Principal(IAbstractDomain):
    """
    The caller behind a verified token

    Attributes:
    ----------
        name (str):
            Token name
        description (str):
            What the token is for
        delegate (bool):
            Whether the token may act for a caller named in the `X-Fortress-Caller` header

    """

    model_config = ConfigDict(frozen=True)  # immutable

    name: str = Field(
        ...,
        description="[Required] Token name",
    )
    description: str = Field(
        default="",
        description="[Optional] What the token is for",
    )
    delegate: bool = Field(
        default=False,
        description="[Optional] Whether the token may act for another caller",
    )


class TokenAuth:
    """
    Bearer token auth, the tokens are the secrets of the entries in the setting

    To rotate a token, replace its secret and restart. To kill it, remove the entry and restart.

    Args:
    ----------
        setting (AuthSetting):
            Auth setting with the token entries

    Attributes:
    ----------
        setting (AuthSetting):
            The setting in force

    Methods:
    ----------
        token(name) -> str:
            The secret of an entry
        verify(raw) -> Principal:
            Check a bearer token, raises AuthError when rejected

    Example:
    ----------
    >>> from app.service._common.auth import TokenAuth
    >>> from app.setting.service import AuthSetting
    >>> auth = TokenAuth(AuthSetting(tokens={"alice": "<at least 32 characters>"}))
    >>> auth.token("alice")                 # The secret of an entry
    >>> auth.verify("bearer-token")         # Verify a bearer token

    """

    def __init__(
        self,
        setting: AuthSetting,
    ) -> None:
        self._setting: AuthSetting = setting
        self._entries: dict[str, TokenSetting] = {t.name: t for t in setting.tokens}

    @property
    def setting(self) -> AuthSetting:
        return self._setting

    def token(
        self,
        name: str,
    ) -> str:
        _entry: TokenSetting | None = self._entries.get(name)
        if _entry is None:
            raise ValueError(f"unknown token {name!r}")
        _secret: str = _entry.token.get_secret_value()
        return _secret

    def verify(
        self,
        raw: str,
    ) -> Principal:
        """Verify a raw token and return the corresponding principal."""
        if not isinstance(raw, str) or not raw:
            raise AuthError("malformed")

        # Digests have one length, so the comparison does not tell how long a secret is
        _raw: bytes = hashlib.sha256(raw.encode()).digest()
        _hit: TokenSetting | None = None
        for _entry in self._entries.values():
            _secret: bytes = hashlib.sha256(_entry.token.get_secret_value().encode()).digest()
            # Every entry is compared, a match does not return early
            if hmac.compare_digest(_secret, _raw):
                _hit = _entry

        if _hit is None:
            raise AuthError("mismatch")

        _principal: Principal = Principal(
            name=_hit.name,
            description=_hit.description,
            delegate=_hit.delegate,
        )
        return _principal
