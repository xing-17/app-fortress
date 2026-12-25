from __future__ import annotations

from typing import ClassVar

from fortress_region.client.oss.client import OSSClient
from fortress_region.identity.aliyun.identity import AliyunIdentity
from fortress_region.identity.aliyun.identitysecret import AliyunIdentitySecret
from fortress_region.internal.constant.aliyunidentitytype import AliyunIdentityType

from fortress_app.mount._common import BaseMount, DRASecret


class OSSMount(BaseMount):
    """An OSS vault, read through the S3 compatible API of OSS, see `BaseMount`."""

    # ---------- Class variables ----------
    filesystem: ClassVar[str] = "oss"

    # ---------- Public methods ----------
    def identity(self) -> AliyunIdentity:
        if self.setting.access_key_id is None:
            return AliyunIdentity.default()
        return AliyunIdentity(
            name=f"{self.setting.name}_ak",
            type=AliyunIdentityType.AK,
            access_key_id=self.setting.access_key_id.get_secret_value(),
            access_key_secret=self.setting.access_key_secret.get_secret_value(),
        )

    def secret(self) -> DRASecret:
        _found: AliyunIdentitySecret = self.identity().as_secret()
        return DRASecret(
            scope=self.root,
            endpoint=OSSClient.resolve_endpoint(
                region=self.setting.region,
                in_vpc=self.setting.in_vpc,
            ),
            region=self.setting.region,
            url_style="vhost",
            key_id=_found.access_key_id,
            secret=_found.access_key_secret,
            session_token=_found.security_token,
        )

    # ---------- Private methods ----------
    def _build_root(self) -> str:
        return self._join(f"s3://{self.setting.bucket}")
