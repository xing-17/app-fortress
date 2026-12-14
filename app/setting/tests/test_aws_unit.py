from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.platform import Platform
from app.internal.constant.storesystem import StoreSystem
from app.setting import (
    AWSIdentitySetting,
    LambdaComputeSetting,
    S3StoreSetting,
    S3VaultSetting,
    UnionComputeSetting,
    UnionIdentitySetting,
    UnionStoreSetting,
    UnionVaultSetting,
)


class TestAWSIdentitySetting:
    def test_defaults(self):
        _s = AWSIdentitySetting(name="x")
        assert _s.platform == Platform.AWS
        assert _s.type == AWSIdentityType.CHAIN
        assert _s.access_key_id is None
        assert _s.secret_access_key is None
        assert _s.session_token is None
        assert _s.region is None

    def test_credentials_and_osenv_fields(self):
        _s = AWSIdentitySetting(
            name="x",
            type="ak",
            access_key_id="id",
            osenv_secret_access_key="SECRET_ENV",
            osenv_session_token="TOKEN_ENV",
            osenv_region="REGION_ENV",
        )
        assert _s.type == AWSIdentityType.AK
        assert _s.osenv_secret_access_key == "SECRET_ENV"
        assert _s.osenv_session_token == "TOKEN_ENV"
        assert _s.osenv_region == "REGION_ENV"

    def test_invalid_type_is_rejected(self):
        with pytest.raises(ValidationError):
            AWSIdentitySetting(name="x", type="bogus")

    def test_platform_is_fixed(self):
        with pytest.raises(ValidationError):
            AWSIdentitySetting(name="x", platform="local")

    def test_frn(self):
        assert AWSIdentitySetting(name="x").frn == "setting:identity:platform=aws:name=x"

    def test_union_dispatches_on_platform(self):
        _s = TypeAdapter(UnionIdentitySetting).validate_python({"name": "a", "platform": "aws"})
        assert isinstance(_s, AWSIdentitySetting)


class TestS3VaultSetting:
    def test_defaults(self):
        _s = S3VaultSetting(name="v", bucket="b", region="us-east-1")
        assert _s.platform == Platform.AWS
        assert _s.filesystem == AssetFilesystem.S3
        assert _s.prefix == ""
        assert _s.endpoint_url is None
        assert _s.connect_timeout == 120.0
        assert _s.identity is None

    def test_requires_bucket_and_region(self):
        with pytest.raises(ValidationError):
            S3VaultSetting(name="v", region="us-east-1")
        with pytest.raises(ValidationError):
            S3VaultSetting(name="v", bucket="b")

    def test_timeout_must_be_positive(self):
        with pytest.raises(ValidationError):
            S3VaultSetting(name="v", bucket="b", region="r", connect_timeout=0)

    def test_discriminators_are_fixed(self):
        with pytest.raises(ValidationError):
            S3VaultSetting(name="v", bucket="b", region="r", filesystem="oss")
        with pytest.raises(ValidationError):
            S3VaultSetting(name="v", bucket="b", region="r", platform="aliyun")

    def test_identity_accepts_name_and_nested_setting(self):
        assert S3VaultSetting(name="v", bucket="b", region="r", identity="id").identity == "id"
        _s = S3VaultSetting(name="v", bucket="b", region="r", identity={"name": "id", "platform": "aws"})
        assert isinstance(_s.identity, AWSIdentitySetting)

    def test_union_dispatches_on_filesystem(self):
        _s = TypeAdapter(UnionVaultSetting).validate_python(
            {"name": "v", "filesystem": "s3", "bucket": "b", "region": "r"}
        )
        assert isinstance(_s, S3VaultSetting)


class TestS3StoreSetting:
    def test_defaults(self):
        _s = S3StoreSetting(name="s", bucket="b", region="us-east-1")
        assert _s.platform == Platform.AWS
        assert _s.storesystem == StoreSystem.S3
        assert _s.prefix is None
        assert _s.endpoint_url is None
        assert _s.identity is None

    def test_requires_bucket_and_region(self):
        with pytest.raises(ValidationError):
            S3StoreSetting(name="s", region="r")
        with pytest.raises(ValidationError):
            S3StoreSetting(name="s", bucket="b")

    def test_discriminators_are_fixed(self):
        with pytest.raises(ValidationError):
            S3StoreSetting(name="s", bucket="b", region="r", storesystem="oss")
        with pytest.raises(ValidationError):
            S3StoreSetting(name="s", bucket="b", region="r", platform="aliyun")

    def test_union_dispatches_on_storesystem(self):
        _s = TypeAdapter(UnionStoreSetting).validate_python(
            {"name": "s", "storesystem": "s3", "bucket": "b", "region": "r"}
        )
        assert isinstance(_s, S3StoreSetting)


class TestLambdaComputeSetting:
    def test_defaults(self):
        _s = LambdaComputeSetting(name="c", function_name="fn", region="us-east-1")
        assert _s.platform == Platform.AWS
        assert _s.runtime == ComputeRuntime.LAMBDA
        assert _s.qualifier == "$LATEST"
        assert _s.endpoint_url is None
        assert _s.timeout_seconds == 600
        assert _s.max_workers == 8
        assert _s.identity is None

    def test_requires_function_name_and_region(self):
        with pytest.raises(ValidationError):
            LambdaComputeSetting(name="c", region="r")
        with pytest.raises(ValidationError):
            LambdaComputeSetting(name="c", function_name="fn")

    def test_bounds(self):
        with pytest.raises(ValidationError):
            LambdaComputeSetting(name="c", function_name="fn", region="r", timeout_seconds=0)
        with pytest.raises(ValidationError):
            LambdaComputeSetting(name="c", function_name="fn", region="r", max_workers=0)

    def test_discriminators_are_fixed(self):
        with pytest.raises(ValidationError):
            LambdaComputeSetting(name="c", function_name="fn", region="r", runtime="fc")
        with pytest.raises(ValidationError):
            LambdaComputeSetting(name="c", function_name="fn", region="r", platform="aliyun")

    def test_union_dispatches_on_runtime(self):
        _s = TypeAdapter(UnionComputeSetting).validate_python(
            {"name": "c", "runtime": "lambda", "function_name": "fn", "region": "r"}
        )
        assert isinstance(_s, LambdaComputeSetting)
