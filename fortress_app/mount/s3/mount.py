from __future__ import annotations

from typing import ClassVar

from fortress_region.client.s3.client import S3Client
from fortress_region.identity.aws.identity import AWSIdentity
from fortress_region.identity.aws.identitysecret import AWSIdentitySecret
from fortress_region.internal.constant.awsidentitytype import AWSIdentityType

from fortress_app.mount._common import BaseMount, DRASecret


class S3Mount(BaseMount):
    """An S3 vault, see `BaseMount`."""

    # ---------- Class variables ----------
    filesystem: ClassVar[str] = "s3"

    # ---------- Public methods ----------
    def identity(self) -> AWSIdentity:
        _setting = self.setting.identity
        if _setting is None:
            return AWSIdentity.default()
        _key_id = _setting.access_key_id
        _key_secret = _setting.access_key_secret
        return AWSIdentity(
            name=f"{self.setting.bucket}_identity",
            type=AWSIdentityType.AK if _key_id else AWSIdentityType.CHAIN,
            access_key_id=_key_id.get_secret_value() if _key_id else None,
            secret_access_key=_key_secret.get_secret_value() if _key_secret else None,
            role_arn=_setting.role_arn,
            external_id=_setting.external_id,
        )

    def secret(self) -> DRASecret:
        _found: AWSIdentitySecret = self.identity().as_secret()
        return DRASecret(
            scope=self.root,
            endpoint=S3Client.resolve_endpoint(
                region=self.setting.region,
                endpoint_url=self.setting.endpoint,
            ),
            region=self.setting.region,
            url_style=S3Client.resolve_url_style(
                bucket=self.setting.bucket,
                endpoint_url=self.setting.endpoint,
            ),
            use_ssl=S3Client.resolve_use_ssl(self.setting.endpoint),
            key_id=_found.access_key_id,
            secret=_found.secret_access_key,
            session_token=_found.session_token,
        )

    # ---------- Private methods ----------
    def _build_root(self) -> str:
        return self._join(f"s3://{self.setting.bucket}")
