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
        if self.setting.access_key_id is None:
            return AWSIdentity.default()
        return AWSIdentity(
            name=f"{self.setting.name}_ak",
            type=AWSIdentityType.AK,
            access_key_id=self.setting.access_key_id.get_secret_value(),
            secret_access_key=self.setting.access_key_secret.get_secret_value(),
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
