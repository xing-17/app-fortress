from __future__ import annotations

import boto3
import pytest
from moto import mock_aws
from pydantic import ValidationError

from app.internal.constant.assetfilekind import AssetFileKind
from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.platform import Platform
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.asset.s3.asset import S3Asset
from app.resource.asset.s3.vault import S3Vault
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.identity.local.identity import LocalIdentity
from app.setting._vault import S3VaultSetting

_BUCKET = "fortress-test-bucket"
_REGION = "us-east-1"


def _identity() -> AWSIdentity:
    return AWSIdentity(
        name="id",
        type=AWSIdentityType.AK,
        access_key_id="testing",
        secret_access_key="testing",
        region=_REGION,
    )


@pytest.fixture(autouse=True)
def _reset_state():
    GlobalIdentities.reset()
    S3Client.reset()
    AWSIdentity._sessions.clear()
    yield
    GlobalIdentities.reset()
    S3Client.reset()
    AWSIdentity._sessions.clear()


class TestS3VaultInit:
    def test_missing_bucket_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Vault(region=_REGION)

    def test_missing_region_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Vault(bucket=_BUCKET)

    def test_filesystem_and_platform_are_fixed(self):
        vault = S3Vault(bucket=_BUCKET, region=_REGION)
        assert vault.filesystem == AssetFilesystem.S3
        assert vault.platform == Platform.AWS

    def test_default_identity_is_aws_identity_default(self):
        vault = S3Vault(bucket=_BUCKET, region=_REGION)
        assert vault.identity.name == AWSIdentity.default().name

    def test_default_prefix_is_vault(self):
        assert S3Vault(bucket=_BUCKET, region=_REGION).prefix == "vault"

    def test_prefix_is_normalised(self):
        assert S3Vault(bucket=_BUCKET, region=_REGION, prefix="/a/b/").prefix == "a/b"

    def test_non_positive_timeout_is_rejected(self):
        with pytest.raises(ValidationError):
            S3Vault(bucket=_BUCKET, region=_REGION, connect_timeout=0)


class TestS3VaultIdentity:
    def test_instance_is_kept(self):
        identity = _identity()
        assert S3Vault(bucket=_BUCKET, region=_REGION, identity=identity).identity is identity

    def test_name_is_resolved_from_global_identities(self):
        identity = AWSIdentity(name="registered_aws_identity")
        GlobalIdentities.identities = {"registered_aws_identity": identity}
        vault = S3Vault(bucket=_BUCKET, region=_REGION, identity="registered_aws_identity")
        assert vault.identity is identity

    def test_wrong_platform_identity_is_rejected(self):
        with pytest.raises(ValidationError):
            S3Vault(bucket=_BUCKET, region=_REGION, identity=LocalIdentity(name="x"))


class TestS3VaultFromSetting:
    def test_copies_fields(self):
        setting = S3VaultSetting(
            name="my_vault",
            bucket=_BUCKET,
            region=_REGION,
            prefix="p",
            endpoint_url="http://127.0.0.1:5000",
            connect_timeout=9.0,
            description="d",
            tags={"env": "test"},
        )
        vault = S3Vault.from_setting(setting)
        assert vault.name == "my_vault"
        assert vault.bucket == _BUCKET
        assert vault.region == _REGION
        assert vault.prefix == "p"
        assert vault.endpoint_url == "http://127.0.0.1:5000"
        assert vault.connect_timeout == 9.0
        assert vault.description == "d"
        assert vault.tags["env"] == "test"

    def test_nested_identity_setting_is_converted(self):
        setting = S3VaultSetting(
            name="my_vault",
            bucket=_BUCKET,
            region=_REGION,
            identity={"name": "id", "platform": "aws", "type": "ak", "access_key_id": "a", "secret_access_key": "b"},
        )
        vault = S3Vault.from_setting(setting)
        assert isinstance(vault.identity, AWSIdentity)
        assert vault.identity.access_key_id == "a"


class TestS3VaultProperties:
    def test_uri(self):
        assert S3Vault(bucket=_BUCKET, region=_REGION, prefix="p").uri == f"s3://{_BUCKET}/p"

    def test_frn(self):
        _frn = S3Vault(bucket=_BUCKET, region=_REGION, prefix="p").frn
        assert _frn == f"vault:platform=aws:bucket={_BUCKET}:prefix=p"


class TestS3VaultAsset:
    def test_asset_joins_vault_prefix_and_rel(self):
        asset = S3Vault(bucket=_BUCKET, region=_REGION, prefix="v", identity=_identity()).asset("a/b")
        assert isinstance(asset, S3Asset)
        assert asset.prefix == "v/a/b"
        assert asset.bucket == _BUCKET
        assert asset.region == _REGION

    def test_rel_slashes_are_stripped(self):
        asset = S3Vault(bucket=_BUCKET, region=_REGION, prefix="v", identity=_identity()).asset("/a/")
        assert asset.prefix == "v/a"

    def test_asset_inherits_vault_settings(self):
        identity = _identity()
        vault = S3Vault(
            bucket=_BUCKET,
            region=_REGION,
            endpoint_url="http://127.0.0.1:5000",
            connect_timeout=9.0,
            identity=identity,
        )
        asset = vault.asset("a", filekind=AssetFileKind.PARQUET, partitions=["year"])
        assert asset.identity is identity
        assert asset.endpoint_url == "http://127.0.0.1:5000"
        assert asset.connect_timeout == 9.0
        assert asset.filekind == AssetFileKind.PARQUET
        assert asset.partitions == ["year"]

    def test_dotdot_rel_is_just_an_opaque_key(self):
        asset = S3Vault(bucket=_BUCKET, region=_REGION, prefix="v", identity=_identity()).asset("../x")
        assert asset.bucket == _BUCKET
        assert asset.prefix.startswith("v/")


class TestS3VaultEndToEnd:
    def test_write_via_assetfile_then_list_via_asset(self):
        with mock_aws():
            boto3.client(
                "s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing"
            ).create_bucket(Bucket=_BUCKET)
            vault = S3Vault(bucket=_BUCKET, region=_REGION, identity=_identity())
            asset = vault.asset("prices", filekind=AssetFileKind.PARQUET, partitions=["year"])
            asset.assetfile("data.parquet", partitions={"year": "2026"}).write_bytes(b"payload")
            _files = asset.list_assetfiles()
            assert [f.key for f in _files] == ["vault/prices/year=2026/data.parquet"]
            assert _files[0].partitions == {"year": "2026"}
            assert _files[0].read_bytes() == b"payload"
