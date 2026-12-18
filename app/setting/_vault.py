from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import Field, model_validator

from app.internal.abstract.setting import IAbstractSetting
from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.platform import Platform
from app.setting._identity import (
    AbstractIdentitySetting,
    AliyunIdentitySetting,
    AWSIdentitySetting,
    LocalIdentitySetting,
)
from app.setting._source import UnionSourceSetting

VAULT_NAME_PATTERN: str = r"^[A-Za-z0-9_]+$"


class AbstractVaultSetting(IAbstractSetting):
    """
    A vault, the root of one data lake, every path of the vault is derived from it.

    Attributes:
    ----------
        name (str): Vault name, unique in the system
        filesystem (AssetFilesystem): Vault filesystem type
        platform (Platform): Vault operating platform
        identity (AbstractIdentitySetting | str | None): Identity configuration or name for vault access
        description (str): Vault description information
        sources (list[UnionSourceSetting]): Sources that write into this vault, names unique in the vault

    """

    name: str = Field(
        ...,
        description="[Required] Vault name",
        pattern=VAULT_NAME_PATTERN,
    )
    filesystem: AssetFilesystem = Field(
        ...,
        description="[discriminator] Vault filesystem type",
    )
    platform: Platform = Field(
        ...,
        description="[Required] Vault platform type",
    )
    identity: AbstractIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] identity for the vault access",
    )
    description: str = Field(
        default="",
        description="[Optional] description of the vault",
    )
    sources: list[UnionSourceSetting] = Field(
        default_factory=list,
        description="[Optional] Sources that write into this vault",
    )

    @model_validator(mode="after")
    def _check_source_names(self) -> AbstractVaultSetting:
        _names = [_s.name for _s in self.sources]
        _dup = sorted({_n for _n in _names if _names.count(_n) > 1})
        if _dup:
            _expr: str = f"{', '.join(_dup)}"
            _msg: str = f"duplicate source name in vault {self.name}: {_expr}"
            raise ValueError(_msg)
        return self


class LocalVaultSetting(AbstractVaultSetting):
    """
    Local vault, the root is a directory.

    Attributes:
    ----------
        path (str): Root directory of the vault
        identity (LocalIdentitySetting | str | None): Local identity for the vault access
        platform (Literal[Platform.LOCAL]): fixed as LOCAL
        filesystem (Literal[AssetFilesystem.LOCAL]): fixed as LOCAL

    """

    path: str = Field(
        ...,
        description="[Required] Root directory of the vault",
    )
    identity: LocalIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] Local identity for the vault access",
    )
    platform: Literal[Platform.LOCAL] = Platform.LOCAL
    filesystem: Literal[AssetFilesystem.LOCAL] = AssetFilesystem.LOCAL


class OSSVaultSetting(AbstractVaultSetting):
    """
    OSS vault, the root is a key prefix of a bucket.

    Attributes:
    ----------
        bucket (str): OSS bucket name
        region (str): OSS region
        prefix (str): Key prefix of the vault root
        in_vpc (bool): Access OSS inside the VPC (default False)
        connect_timeout (float): Connect and read timeout in seconds (default 120)
        identity (AliyunIdentitySetting | str | None): Aliyun identity for the vault access
        platform (Literal[Platform.ALIYUN]): fixed as ALIYUN
        filesystem (Literal[AssetFilesystem.OSS]): fixed as OSS

    """

    bucket: str = Field(
        ...,
        description="[Required] OSS bucket name",
    )
    region: str = Field(
        ...,
        description="[Required] OSS region",
    )
    prefix: str = Field(
        default="",
        description="[Optional] Key prefix of the vault root",
    )
    in_vpc: bool = Field(
        default=False,
        description="[Optional] Access OSS inside the VPC",
    )
    connect_timeout: float = Field(
        default=120.0,
        gt=0,
        description="[Optional] Connect and read timeout in seconds",
    )
    identity: AliyunIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] Aliyun identity for the vault access",
    )
    platform: Literal[Platform.ALIYUN] = Platform.ALIYUN
    filesystem: Literal[AssetFilesystem.OSS] = AssetFilesystem.OSS


class S3VaultSetting(AbstractVaultSetting):
    """
    S3 vault, the root is a key prefix of a bucket.

    Attributes:
    ----------
        bucket (str): S3 bucket name
        region (str): S3 bucket region
        prefix (str): Key prefix of the vault root
        endpoint_url (str | None): Custom endpoint for S3-compatible services, default AWS
        connect_timeout (float): Connect and read timeout in seconds (default 120)
        identity (AWSIdentitySetting | str | None): AWS identity for the vault access
        platform (Literal[Platform.AWS]): fixed as AWS
        filesystem (Literal[AssetFilesystem.S3]): fixed as S3

    """

    bucket: str = Field(
        ...,
        description="[Required] S3 bucket name",
    )
    region: str = Field(
        ...,
        description="[Required] S3 bucket region",
    )
    prefix: str = Field(
        default="",
        description="[Optional] Key prefix of the vault root",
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
    identity: AWSIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] AWS identity for the vault access",
    )
    platform: Literal[Platform.AWS] = Platform.AWS
    filesystem: Literal[AssetFilesystem.S3] = AssetFilesystem.S3


UnionVaultSetting = Annotated[
    Union[
        LocalVaultSetting,
        OSSVaultSetting,
        S3VaultSetting,
    ],
    Field(discriminator="filesystem"),
]
