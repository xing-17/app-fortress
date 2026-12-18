from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from app.internal.abstract.domain import secret_field
from app.internal.constant.platform import Platform
from app.resource.identity._common._identitysecret import BaseIdentitySecret


@dataclass(kw_only=True, frozen=True)
class AWSIdentitySecret(BaseIdentitySecret):
    """
    AWS secret, produced in real time by AWSIdentity.as_secret()

    Attributes:
    ----------
        platform (Platform):
            Platform type, fixed as Platform.AWS

    Args:
    ----------
        access_key_id (str):
            AWS access key ID
        secret_access_key (str):
            AWS secret access key
        session_token (str | None):
            Session token of temporary credentials, None for long-lived keys

    Example:
    ----------
        >>> secret = AWSIdentitySecret(access_key_id="AKIAEXAMPLE", secret_access_key="secretvalue")
        >>> secret.secret_access_key
        'secretvalue'

    """

    # Enforced public class variables
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    access_key_id: str
    secret_access_key: str = secret_field()
    session_token: str | None = secret_field(default=None)
