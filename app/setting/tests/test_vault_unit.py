from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.platform import Platform
from app.setting import (
    ABSSourceSetting,
    AliyunIdentitySetting,
    LocalIdentitySetting,
    LocalVaultSetting,
    OSSVaultSetting,
    RBASourceSetting,
    UnionVaultSetting,
)


class TestUnionVaultSetting:
    def test_dispatches_on_filesystem(self):
        _adapter = TypeAdapter(UnionVaultSetting)
        assert isinstance(
            _adapter.validate_python({"name": "v", "filesystem": "local", "path": "./l"}),
            LocalVaultSetting,
        )
        assert isinstance(
            _adapter.validate_python({"name": "v", "filesystem": "oss", "bucket": "b", "region": "r"}),
            OSSVaultSetting,
        )

    def test_unknown_filesystem_is_rejected(self):
        with pytest.raises(ValidationError):
            TypeAdapter(UnionVaultSetting).validate_python({"name": "v", "filesystem": "unknown"})

    def test_missing_filesystem_is_rejected(self):
        with pytest.raises(ValidationError):
            TypeAdapter(UnionVaultSetting).validate_python({"name": "v", "path": "./l"})


class TestVaultName:
    def test_name_is_required(self):
        with pytest.raises(ValidationError):
            LocalVaultSetting(path="./l")

    @pytest.mark.parametrize("name", ["", "a-b", "a b", "a/b", "中文"])
    def test_name_pattern_is_enforced(self, name):
        with pytest.raises(ValidationError):
            LocalVaultSetting(name=name, path="./l")

    def test_name_accepts_letters_digits_underscore(self):
        assert LocalVaultSetting(name="Prod_01", path="./l").name == "Prod_01"


class TestVaultSources:
    def test_defaults_to_no_sources_and_is_not_shared(self):
        _a, _b = LocalVaultSetting(name="a", path="./l"), LocalVaultSetting(name="b", path="./l")
        assert _a.sources == []
        _a.sources.append(ABSSourceSetting(name="s"))
        assert _b.sources == []

    def test_sources_dispatch_on_provider(self):
        _s = LocalVaultSetting(
            name="v",
            path="./l",
            sources=[{"name": "a", "provider": "abs"}, {"name": "r", "provider": "rba"}],
        )
        assert isinstance(_s.sources[0], ABSSourceSetting)
        assert isinstance(_s.sources[1], RBASourceSetting)

    def test_duplicate_source_name_is_rejected(self):
        with pytest.raises(ValidationError, match="duplicate source name in vault v: a"):
            OSSVaultSetting(
                name="v",
                bucket="b",
                region="r",
                sources=[{"name": "a", "provider": "abs"}, {"name": "a", "provider": "rba"}],
            )

    def test_invalid_source_is_rejected(self):
        with pytest.raises(ValidationError):
            LocalVaultSetting(name="v", path="./l", sources=[{"name": "a", "provider": "unknown"}])


class TestLocalVaultSetting:
    def test_defaults(self):
        _s = LocalVaultSetting(name="v", path="./l")
        assert _s.filesystem == AssetFilesystem.LOCAL
        assert _s.platform == Platform.LOCAL
        assert _s.identity is None
        assert _s.description == ""

    def test_requires_path(self):
        with pytest.raises(ValidationError):
            LocalVaultSetting(name="v")

    def test_discriminators_are_fixed(self):
        with pytest.raises(ValidationError):
            LocalVaultSetting(name="v", path="./l", filesystem="oss")
        with pytest.raises(ValidationError):
            LocalVaultSetting(name="v", path="./l", platform="aliyun")

    def test_identity_accepts_name_and_nested_setting(self):
        assert LocalVaultSetting(name="v", path="./l", identity="id").identity == "id"
        _s = LocalVaultSetting(name="v", path="./l", identity={"name": "id", "platform": "local"})
        assert isinstance(_s.identity, LocalIdentitySetting)

    def test_identity_rejects_other_platform(self):
        with pytest.raises(ValidationError):
            LocalVaultSetting(name="v", path="./l", identity={"name": "id", "platform": "aliyun"})
        with pytest.raises(ValidationError):
            LocalVaultSetting(name="v", path="./l", identity=AliyunIdentitySetting(name="id"))


class TestOSSVaultSetting:
    def test_defaults(self):
        _s = OSSVaultSetting(name="v", bucket="b", region="r")
        assert _s.filesystem == AssetFilesystem.OSS
        assert _s.platform == Platform.ALIYUN
        assert _s.prefix == ""
        assert _s.in_vpc is False
        assert _s.connect_timeout == 120.0
        assert _s.identity is None

    def test_requires_bucket_and_region(self):
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", bucket="b")
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", region="r")

    def test_timeout_must_be_positive(self):
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", bucket="b", region="r", connect_timeout=0)

    def test_discriminators_are_fixed(self):
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", bucket="b", region="r", filesystem="local")
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", bucket="b", region="r", platform="local")

    def test_identity_accepts_name_and_nested_setting(self):
        assert OSSVaultSetting(name="v", bucket="b", region="r", identity="id").identity == "id"
        _s = OSSVaultSetting(name="v", bucket="b", region="r", identity={"name": "id", "platform": "aliyun"})
        assert isinstance(_s.identity, AliyunIdentitySetting)

    def test_identity_rejects_other_platform(self):
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", bucket="b", region="r", identity={"name": "id", "platform": "local"})
        with pytest.raises(ValidationError):
            OSSVaultSetting(name="v", bucket="b", region="r", identity=LocalIdentitySetting(name="id"))
