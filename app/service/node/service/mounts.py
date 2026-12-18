from __future__ import annotations

from app.internal.util.partition import IPartition
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.constant.constant import Kind
from app.resource.source._common._dataset import BaseDataset
from app.resource.vault import Vault, vault_root
from app.service.node.dra.mount import DRAMount
from app.setting._vault import LocalVaultSetting, OSSVaultSetting, S3VaultSetting


def dataset_mount(
    vault: Vault,
    dataset: BaseDataset,
) -> DRAMount:
    """
    How the query engine reads the origin tier of a dataset: its partitions folder, the files of all partitions.

    The scope is the partitions folder alone, a query can read nothing else of the vault. The credentials are
    those of the vault identity as they are now, so a session asks again to refresh them.

    Raises:
    ----------
        ValueError: The vault was built without a setting.
        NotImplementedError: The filesystem of the vault has no mount.

    """
    if vault.setting is None:
        _msg: str = f"Vault '{vault.name}' was built without a setting, it cannot be mounted"
        raise ValueError(_msg)

    _setting = vault.setting
    _layout: AssetLayout = AssetLayout(source=dataset.source, dataset=dataset.name)
    _scope: str = f"{vault_root(_setting)}/{_layout.kind_path(Kind.PARTITIONS)}/"
    if dataset.partitions:
        _pattern: str = f"{_scope}{IPartition.to_pattern(dataset.partitions)}/*.parquet"
    else:
        _pattern = f"{_scope}*.parquet"

    if isinstance(_setting, LocalVaultSetting):
        return DRAMount(
            scheme="file",
            pattern=_pattern,
            scope=_scope,
            partitions=list(dataset.partitions),
        )

    if isinstance(_setting, S3VaultSetting):
        from app.resource._client.s3.client import S3Client

        _aws = vault.identity.as_secret()
        return DRAMount(
            scheme="s3",
            pattern=_pattern,
            scope=_scope,
            partitions=list(dataset.partitions),
            endpoint=S3Client.resolve_endpoint(region=_setting.region, endpoint_url=_setting.endpoint_url),
            region=_setting.region,
            url_style=S3Client.resolve_url_style(bucket=_setting.bucket, endpoint_url=_setting.endpoint_url),
            use_ssl=S3Client.resolve_use_ssl(_setting.endpoint_url),
            key_id=_aws.access_key_id,
            secret=_aws.secret_access_key,
            session_token=_aws.session_token,
        )

    if isinstance(_setting, OSSVaultSetting):
        from app.resource._client.oss.client import OSSClient

        _aliyun = vault.identity.as_secret()
        return DRAMount(
            scheme="s3",
            pattern=_pattern,
            scope=_scope,
            partitions=list(dataset.partitions),
            endpoint=OSSClient.resolve_endpoint(region=_setting.region, in_vpc=_setting.in_vpc),
            region=_setting.region,
            url_style="vhost",
            key_id=_aliyun.access_key_id,
            secret=_aliyun.access_key_secret,
            session_token=_aliyun.security_token,
        )

    _msg = f"Vault '{vault.name}': no mount for filesystem '{_setting.filesystem}'"
    raise NotImplementedError(_msg)
