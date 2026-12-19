from __future__ import annotations

from typing import TypeVar

from app.protocol.storage.storage import Storage
from app.resource._client.local.client import LocalObjectClient
from app.resource.identity._common._factory import IdentityFactory
from app.resource.identity._common._identity import BaseIdentity
from app.resource.vault.object_storage import ObjectStorage
from app.setting._vault import (
    AbstractVaultSetting,
    LocalVaultSetting,
    OSSVaultSetting,
    S3VaultSetting,
)

_Identity = TypeVar("_Identity", bound=BaseIdentity)


def resolve_identity(
    setting: AbstractVaultSetting,
    identity: BaseIdentity | None = None,
) -> BaseIdentity | None:
    """
    The identity a vault accesses its bucket with, None for a local vault (it has no credentials).

    Args:
    ----------
        setting (AbstractVaultSetting):
            Vault setting.
        identity (BaseIdentity | None):
            Resolved identity, needed when the setting names one; without both the platform default is used.

    Raises:
    ----------
        ValueError: The setting names an identity and none is passed, or the identity is of another platform.

    """
    if isinstance(setting, S3VaultSetting):
        from app.resource.identity.aws.identity import AWSIdentity

        return _resolve_identity(setting, identity, AWSIdentity)
    if isinstance(setting, OSSVaultSetting):
        from app.resource.identity.aliyun.identity import AliyunIdentity

        return _resolve_identity(setting, identity, AliyunIdentity)
    return None


def build_storage(
    setting: AbstractVaultSetting,
    identity: BaseIdentity | None = None,
) -> Storage:
    """
    Build the `Storage` of a vault, the sources of the vault write through it.

    Cloud clients are imported here, so a local deployment does not need boto3 or the Aliyun SDK.

    Args:
    ----------
        setting (AbstractVaultSetting):
            Vault setting.
        identity (BaseIdentity | None):
            Resolved identity, needed when the setting names one; without both the platform default is used.

    Returns:
    ----------
        Storage: Rooted at the path of the vault, or at its prefix in the bucket.

    Raises:
    ----------
        NotImplementedError: The filesystem of the vault has no storage.
        ValueError: The setting names an identity and none is passed, or the identity is of another platform.

    """
    if isinstance(setting, LocalVaultSetting):
        return ObjectStorage(LocalObjectClient(setting.path))

    if isinstance(setting, S3VaultSetting):
        from app.resource._client.s3.client import S3Client
        from app.resource.identity.aws.identity import AWSIdentity

        _aws = _resolve_identity(setting, identity, AWSIdentity)
        _s3 = S3Client.get_client(
            bucket=setting.bucket,
            region=setting.region,
            identity=_aws,
            endpoint_url=setting.endpoint_url,
            connect_timeout=setting.connect_timeout,
        )
        return ObjectStorage(_s3, setting.prefix)

    if isinstance(setting, OSSVaultSetting):
        from app.resource._client.oss.client import OSSClient
        from app.resource.identity.aliyun.identity import AliyunIdentity

        _aliyun = _resolve_identity(setting, identity, AliyunIdentity)
        _oss = OSSClient.get_client(
            bucket=setting.bucket,
            region=setting.region,
            identity=_aliyun,
            in_vpc=setting.in_vpc,
            connect_timeout=setting.connect_timeout,
        )
        return ObjectStorage(_oss, setting.prefix)

    _msg: str = f"Vault '{setting.name}': no storage for filesystem '{setting.filesystem}'"
    raise NotImplementedError(_msg)


def _resolve_identity(
    setting: AbstractVaultSetting,
    identity: BaseIdentity | None,
    klass: type[_Identity],
) -> _Identity:
    if identity is None:
        if isinstance(setting.identity, str):
            _msg: str = f"Vault '{setting.name}': identity '{setting.identity}' is a name, pass the resolved identity"
            raise ValueError(_msg)
        if setting.identity is None:
            return klass.default()  # type: ignore[attr-defined]
        identity = IdentityFactory.load(setting.identity)
    if not isinstance(identity, klass):
        _msg = f"Vault '{setting.name}': expecting {klass.__name__}, got {type(identity).__name__}"
        raise ValueError(_msg)
    return identity
