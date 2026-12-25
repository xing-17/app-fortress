from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import ClassVar


class NodeAuthError(Exception):
    """
    Request rejected, the message is the same for every cause so a caller learns nothing from it.

    Attributes:
    ----------
        reason (str):
            Why, for the log only.

    """

    def __init__(
        self,
        reason: str,
    ) -> None:
        super().__init__("unauthorized")
        self.reason = reason


@dataclass(
    kw_only=True,
    frozen=True,
)
class NodePrincipal:
    """
    Who a request is for.

    Attributes:
    ----------
        name (str):
            User the host acts for, `host` when it names none.

    """

    name: str


class NodeAuth:
    """
    A host proves itself with the node secret and names the user it acts for.

    Args:
    ----------
        secret (str):
            The node secret, sent as `Authorization: Bearer <secret>`.

    Methods:
    ----------
        verify(authorization: str | None, caller: str | None) -> NodePrincipal:
            The principal of a request, raises NodeAuthError when rejected.

    Example:
    ----------
        >>> auth = NodeAuth("s" * 32)
        >>> auth.verify("Bearer " + "s" * 32, "xingxing").name
        'xingxing'

    """

    # ---------- Class variables ----------
    _caller_pattern: ClassVar[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
    _default_caller: ClassVar[str] = "host"

    # ---------- Instance variables ----------
    _digest: bytes

    def __init__(
        self,
        secret: str,
    ) -> None:
        if not secret:
            raise ValueError("NodeAuth: secret is required")
        self._digest = hashlib.sha256(secret.encode()).digest()

    # ---------- Public methods ----------
    def verify(
        self,
        authorization: str | None,
        caller: str | None,
    ) -> NodePrincipal:
        _scheme: str
        _token: str
        _scheme, _, _token = (authorization or "").partition(" ")
        if _scheme.lower() != "bearer" or not _token.strip():
            raise NodeAuthError("missing bearer token")

        # Digests have one length, so the comparison does not tell how long the secret is
        if not hmac.compare_digest(
            hashlib.sha256(_token.strip().encode()).digest(),
            self._digest,
        ):
            raise NodeAuthError("wrong secret")

        if caller is None:
            return NodePrincipal(name=self._default_caller)
        if not self._caller_pattern.match(caller):
            raise NodeAuthError("malformed caller")
        return NodePrincipal(name=caller)
