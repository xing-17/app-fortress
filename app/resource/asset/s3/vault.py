from __future__ import annotations

import posixpath
from typing import ClassVar

from pydantic import Field, model_validator

from app.internal.constant.assetfilekind import AssetFileKind
from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.platform import Platform
from app.internal.util.frn import IFrn
from app.internal.util.prefix import IPrefix
from app.resource._global.identities import GlobalIdentities
from app.resource.asset._common._vault import BaseVault
from app.resource.asset.s3.asset import S3Asset
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws import AWSIdentity
from app.setting._identity import AbstractIdentitySetting
from app.setting._vault import S3VaultSetting


class S3Vault(BaseVault):
    """
    S3 vault, a collection of S3 assets and their assetfiles.

    Args:
    ----------
        name (str | None):
            Vault name
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        prefix (str):
            S3 key prefix, default "vault"
        endpoint_url (str | None):
            Custom endpoint for S3-compatible services, default AWS
        connect_timeout (float):
            Connect and read timeout in seconds, default 120
        identity (AWSIdentity | AbstractIdentitySetting | str | None):
            AWS identity, default AWSIdentity.default()
        filesystem (Literal[AssetFilesystem.S3]):
            Fixed as AssetFilesystem.S3
        platform (Literal[Platform.AWS]):
            Fixed as Platform.AWS
        description (str):
            Vault description
        tags (dict[str, str]):
            Vault tags

    Methods:
    ----------
        from_setting(cls, setting: S3VaultSetting) -> S3Vault:
            Create an S3Vault from an S3VaultSetting.
        asset(rel, filekind=None, partitions=None) -> S3Asset:
            Create an S3Asset whose prefix is the vault prefix joined with rel.

    Example:
    ----------
        >>> from app.resource.asset.s3.vault import S3Vault
        >>> from app.setting._vault import S3VaultSetting
        >>> setting = S3VaultSetting(name="my_vault", bucket="my-bucket", region="us-east-1")
        >>> vault = S3Vault.from_setting(setting)

    """

    # Enforced public class variables
    filesystem: ClassVar[AssetFilesystem] = AssetFilesystem.S3
    platform: ClassVar[Platform] = Platform.AWS
    default_prefix: ClassVar[str] = "vault"

    # Enforced instance variables
    # [Inherited] name: str | None
    # [Inherited] description: str
    # [Inherited] tags: dict[str, str]
    bucket: str = Field(
        ...,
        description="[Required] S3 bucket name",
    )
    region: str = Field(
        ...,
        description="[Required] S3 bucket region",
    )
    prefix: str | None = Field(
        default=None,
        description="[Optional] S3 key prefix, default /vault",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[Optional] Custom endpoint for S3-compatible services, default AWS",
    )
    connect_timeout: float = Field(
        default=120.0,
        gt=0,
        description="[Optional] Connect and read timeout in seconds",
    )
    identity: AWSIdentity | AbstractIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] AWS identity",
    )

    @model_validator(mode="after")
    def _derive_identity(self) -> "S3Vault":
        _identity: BaseIdentity = GlobalIdentities.resolve(
            value=self.identity,
            default=AWSIdentity.default(),
            platform=Platform.AWS,
        )
        object.__setattr__(self, "identity", _identity)
        return self

    @model_validator(mode="after")
    def _derive_prefix(self) -> "S3Vault":
        _p = IPrefix.resolve(
            value=self.prefix,
            default=self.default_prefix,
        )
        object.__setattr__(self, "prefix", _p)
        return self

    @classmethod
    def from_setting(
        cls,
        setting: S3VaultSetting,
    ) -> S3Vault:
        return cls(
            name=setting.name,
            bucket=setting.bucket,
            region=setting.region,
            prefix=setting.prefix,
            endpoint_url=setting.endpoint_url,
            connect_timeout=setting.connect_timeout,
            identity=setting.identity,
            description=setting.description,
            tags=setting.tags,
        )

    @property
    def uri(self) -> str:
        return f"s3://{self.bucket}/{self.prefix}"

    @property
    def frn(self) -> str:
        return IFrn.resolve(
            [
                "vault",
                f"platform={self.platform}",
                f"bucket={self.bucket}",
                f"prefix={self.prefix}",
            ]
        )

    def asset(
        self,
        rel: str,
        filekind: AssetFileKind | None = None,
        partitions: list[str] | None = None,
    ) -> "S3Asset":
        # S3 keys are opaque strings and ".." is never resolved by the store, so no escape check is needed
        _seg: str = rel.strip("/")
        _key: str = posixpath.join(self.prefix, _seg)
        return S3Asset(
            bucket=self.bucket,
            region=self.region,
            prefix=_key,
            filekind=filekind,
            endpoint_url=self.endpoint_url,
            connect_timeout=self.connect_timeout,
            partitions=partitions,
            identity=self.identity,
            tags=self.tags,
            _authorized=True,
        )
