from __future__ import annotations

import hashlib
import json
import threading
from typing import Any, ClassVar

import boto3
from botocore.credentials import ReadOnlyCredentials
from botocore.exceptions import NoCredentialsError
from pydantic import Field

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.platform import Platform
from app.internal.util.environ import IEnviron
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws.identitysecret import AWSIdentitySecret
from app.setting._identity import AWSIdentitySetting


class AWSIdentity(BaseIdentity):
    """
    AWS Identity

        ref: https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html

    Attributes:
    ----------
        platform (Platform):
            Platform type, fixed as Platform.AWS

    Args:
    ----------
        name (str):
            Identity name
        type (AWSIdentityType):
            Identity type (default 'chain')
        access_key_id (str | None):
            AWS access key ID (default None)
        secret_access_key (str | None):
            AWS secret access key (default None)
        session_token (str | None):
            AWS session token for temporary credentials (default None)
        region (str | None):
            AWS region (default None)
        tags (dict[str, str]):
            Identity tags (default empty)

    Methods:
    ----------
        from_setting(cls, setting: AWSIdentitySetting) -> AWSIdentity:
            Create an AWSIdentity from an AWSIdentitySetting.
        default() -> AWSIdentity:
            An identity on the default boto3 credential chain.
        get_session() -> boto3.Session:
            The boto3 session of this identity, cached per fingerprint. It refreshes temporary credentials itself.
        get_client(service, region=None, **kwargs) -> Any:
            Create a boto3 client of the service on the cached session.
        get_credential() -> ReadOnlyCredentials:
            Resolve the current credentials; raises NoCredentialsError when none can be found.
        as_secret() -> AWSIdentitySecret:
            Resolve the credentials in real time as an AWSIdentitySecret, it may reach the network, do not cache it.
        describe() -> str:
            Description with sensitive values masked.
        sha256() -> str:
            Fingerprint over the unmasked content, different secrets never collide.

    Example:
    ----------
        >>> identity = AWSIdentity(
        ...     name="my_aws_identity",
        ...     type="ak",
        ...     access_key_id="AKIAEXAMPLE",
        ...     secret_access_key="secretvalue",
        ...     region="us-east-1",
        ... )
        >>> s3 = identity.get_client("s3")

    """

    # Enforced public class variables
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced private class variables
    # Sessions cached by identity fingerprint, botocore refreshes temporary credentials inside
    _sessions: ClassVar[dict[str, boto3.Session]] = {}
    # Creating a client from a shared session is not thread safe, serialize it
    _session_guard: ClassVar[threading.RLock] = threading.RLock()

    # Enforced instance variables
    # [Inherited] name: str
    # [Inherited] tags: dict[str, str]
    type: AWSIdentityType = Field(
        default=AWSIdentityType.CHAIN,
        description="AWS identity type",
    )
    access_key_id: str | None = Field(
        default=None,
        description="AWS access key ID",
    )
    secret_access_key: str | None = Field(
        default=None,
        description="AWS secret access key",
    )
    session_token: str | None = Field(
        default=None,
        description="AWS session token",
    )
    region: str | None = Field(
        default=None,
        description="AWS region",
    )

    @classmethod
    def from_setting(
        cls,
        setting: AWSIdentitySetting,
    ) -> AWSIdentity:
        return cls(
            name=getattr(setting, "name"),
            type=getattr(setting, "type"),
            access_key_id=IEnviron.get_variable(
                name=getattr(setting, "osenv_access_key_id"),
                default=getattr(setting, "access_key_id"),
            ),
            secret_access_key=IEnviron.get_variable(
                name=getattr(setting, "osenv_secret_access_key"),
                default=getattr(setting, "secret_access_key"),
            ),
            session_token=IEnviron.get_variable(
                name=getattr(setting, "osenv_session_token"),
                default=getattr(setting, "session_token"),
            ),
            region=IEnviron.get_variable(
                name=getattr(setting, "osenv_region"),
                default=getattr(setting, "region"),
            ),
            tags=getattr(setting, "tags"),
        )

    @classmethod
    def default(cls) -> AWSIdentity:
        return cls(
            name="aws_default_identity",
            type=AWSIdentityType.CHAIN,
        )

    def _build_session(self) -> boto3.Session:
        if self.type == AWSIdentityType.CHAIN:
            return boto3.Session(region_name=self.region)
        elif self.type == AWSIdentityType.AK:
            if not self.access_key_id or not self.secret_access_key:
                raise ValueError("Access key ID and secret access key must be provided for AK identity")
            return boto3.Session(
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                aws_session_token=self.session_token,
                region_name=self.region,
            )
        else:
            raise ValueError(f"Unsupported AWS identity type: {self.type}")

    def get_session(self) -> boto3.Session:
        _key: str = self.sha256()
        with self._session_guard:
            _session: boto3.Session | None = self._sessions.get(_key)
            if _session is None:
                _session = self._build_session()
                self._sessions[_key] = _session
        return _session

    def get_client(
        self,
        service: str,
        region: str | None = None,
        **kwargs: Any,
    ) -> Any:
        _session: boto3.Session = self.get_session()
        with self._session_guard:
            return _session.client(
                service,
                region_name=region or self.region,
                **kwargs,
            )

    def get_credential(self) -> ReadOnlyCredentials:
        _session: boto3.Session = self.get_session()
        _cred = _session.get_credentials()
        if _cred is None:
            raise NoCredentialsError()
        # get_frozen_credentials refreshes expired temporary credentials
        return _cred.get_frozen_credentials()

    def as_secret(self) -> AWSIdentitySecret:
        _cred: ReadOnlyCredentials = self.get_credential()
        return AWSIdentitySecret(
            access_key_id=_cred.access_key,
            secret_access_key=_cred.secret_key,
            session_token=_cred.token or None,
        )

    def _mask_attr(
        self,
        attr_name: str,
    ) -> str | None:
        value: str | None = getattr(self, attr_name, None)
        if not value:
            return None
        if len(value) <= 4:
            return "*" * len(value)
        else:
            return "*" * (len(value) - 4) + value[-4:]

    def sha256(self) -> str:
        # describe() masks secrets and can not be a fingerprint, keys sharing the last 4 chars would collide
        _encoded: bytes = json.dumps(
            self.export(),
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(_encoded).hexdigest()

    def describe(self) -> str:
        _res: dict[str, Any] = self.export()
        _res["access_key_id"] = self._mask_attr("access_key_id")
        _res["secret_access_key"] = self._mask_attr("secret_access_key")
        _res["session_token"] = self._mask_attr("session_token")
        return json.dumps(
            _res,
            indent=4,
            ensure_ascii=False,
            sort_keys=True,
        )
