from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from fortress_app.auth import AccessAuth, NodeAuthError
from fortress_app.setting import AccessSetting

TEAM: str = "team.cloudflareaccess.com"
AUDIENCE: str = "a" * 32


class FakeKeys:
    """A signing key of our own in place of the team's published ones."""

    def __init__(self) -> None:
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def get_signing_key_from_jwt(
        self,
        token: str,
    ) -> Any:
        return SimpleNamespace(key=self.private.public_key())

    def assertion(
        self,
        email: str = "alice@example.com",
        **claims: Any,
    ) -> str:
        _now: datetime = datetime.now(timezone.utc)
        return jwt.encode(
            {
                "email": email,
                "aud": AUDIENCE,
                "iss": f"https://{TEAM}",
                "iat": _now,
                "exp": _now + timedelta(minutes=5),
                **claims,
            },
            self.private,
            algorithm="RS256",
        )


@pytest.fixture(scope="module")
def keys() -> FakeKeys:
    return FakeKeys()


class TestAccessAuth:
    def test_user_is_named_by_the_verified_email(
        self,
        keys: FakeKeys,
    ):
        _auth: AccessAuth = AccessAuth(
            AccessSetting(team_domain=TEAM, users={"alice": "Alice@example.com"}),
            AUDIENCE,
            keys,
        )
        assert _auth.verify(keys.assertion()).name == "alice"

    @pytest.mark.parametrize(
        "claims",
        [
            {"email": "eve@example.com"},
            {"aud": "b" * 32},
            {"iss": "https://other.cloudflareaccess.com"},
            {"exp": datetime(2000, 1, 1, tzinfo=timezone.utc)},
        ],
    )
    def test_anything_else_is_rejected(
        self,
        keys: FakeKeys,
        claims: dict,
    ):
        _auth: AccessAuth = AccessAuth(
            AccessSetting(team_domain=TEAM, users={"alice": "alice@example.com"}),
            AUDIENCE,
            keys,
        )
        with pytest.raises(NodeAuthError):
            _auth.verify(keys.assertion(**claims))
