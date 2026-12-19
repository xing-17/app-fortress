from __future__ import annotations

import pytest

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.resource._client.local.client import LocalObjectClient
from app.resource._client.oss.client import OSSClient
from app.resource._client.s3.client import S3Client
from app.resource.identity.aliyun.identity import AliyunIdentity
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.vault import build_storage
from app.resource.vault.object_storage import ObjectStorage
from app.setting import LocalVaultSetting, OSSVaultSetting, S3VaultSetting
from app.setting._identity import AWSIdentitySetting


@pytest.fixture(autouse=True)
def _reset_clients():
    S3Client.reset()
    OSSClient.reset()
    yield
    S3Client.reset()
    OSSClient.reset()


class TestBuildStorage:
    def test_local_vault_is_rooted_at_its_path(self, tmp_path):
        _setting = LocalVaultSetting(name="v", path=str(tmp_path / "lake"))
        _storage = build_storage(_setting)
        assert isinstance(_storage, ObjectStorage)
        assert isinstance(_storage.client, LocalObjectClient)
        assert _storage.prefix == ""
        assert _storage.client.root == (tmp_path / "lake").resolve()


class TestBuildS3Storage:
    def test_uses_the_bucket_and_prefix_of_the_vault(self):
        _identity = AWSIdentity(name="i", type=AWSIdentityType.AK, access_key_id="a", secret_access_key="s")
        _setting = S3VaultSetting(name="v", bucket="b", region="us-east-1", prefix="lake", endpoint_url="http://x:1")
        _storage = build_storage(_setting, _identity)
        assert isinstance(_storage, ObjectStorage)
        assert _storage.prefix == "lake"
        assert (_storage.client.bucket, _storage.client.region) == ("b", "us-east-1")
        assert _storage.client.endpoint_url == "http://x:1"
        assert _storage.client.identity is _identity

    def test_an_inline_identity_is_loaded(self):
        _inline = AWSIdentitySetting(name="i", type="ak", access_key_id="a", secret_access_key="s")
        _setting = S3VaultSetting(name="v", bucket="b", region="us-east-1", identity=_inline)
        _storage = build_storage(_setting)
        assert isinstance(_storage.client.identity, AWSIdentity)
        assert _storage.client.identity.access_key_id == "a"

    def test_no_identity_falls_back_to_the_default_chain(self):
        _storage = build_storage(S3VaultSetting(name="v", bucket="b", region="us-east-1"))
        assert _storage.client.identity.type == AWSIdentityType.CHAIN

    def test_a_named_identity_must_be_passed_resolved(self):
        _setting = S3VaultSetting(name="v", bucket="b", region="us-east-1", identity="prod")
        with pytest.raises(ValueError, match="prod"):
            build_storage(_setting)

    def test_an_identity_of_another_platform_is_rejected(self):
        _setting = S3VaultSetting(name="v", bucket="b", region="us-east-1")
        with pytest.raises(ValueError, match="AWSIdentity"):
            build_storage(_setting, AliyunIdentity(name="i"))


class TestBuildOSSStorage:
    def test_uses_the_bucket_prefix_and_network_of_the_vault(self):
        _identity = AliyunIdentity(name="i")
        _setting = OSSVaultSetting(name="v", bucket="b", region="cn-hangzhou", prefix="/lake/", in_vpc=True)
        _storage = build_storage(_setting, _identity)
        assert isinstance(_storage, ObjectStorage)
        assert _storage.prefix == "lake"
        assert _storage.client.endpoint == "oss-cn-hangzhou-internal.aliyuncs.com"
        assert _storage.client.identity is _identity

    def test_an_identity_of_another_platform_is_rejected(self):
        _setting = OSSVaultSetting(name="v", bucket="b", region="cn-hangzhou")
        with pytest.raises(ValueError, match="AliyunIdentity"):
            build_storage(_setting, AWSIdentity.default())
