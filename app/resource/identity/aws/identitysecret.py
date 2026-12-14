from __future__ import annotations

from typing import ClassVar

from pydantic import Field, SecretStr

from app.internal.constant.platform import Platform
from app.resource.identity._common._identitysecret import BaseIdentitySecret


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
        secret_access_key (SecretStr):
            AWS secret access key
        session_token (SecretStr | None):
            Session token of temporary credentials, None for long-lived keys

    Example:
    ----------
        >>> secret = AWSIdentitySecret(access_key_id="AKIAEXAMPLE", secret_access_key="secretvalue")
        >>> secret.secret_access_key.get_secret_value()
        'secretvalue'

    """

    # Enforced public class variables
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    access_key_id: str = Field(
        ...,
        description="[Required] AWS access key ID",
    )
    secret_access_key: SecretStr = Field(
        ...,
        description="[Required] AWS secret access key",
    )
    session_token: SecretStr | None = Field(
        default=None,
        description="[Optional] AWS session token",
    )
