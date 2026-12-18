from __future__ import annotations

import json

import pytest

from app.internal.constant.platform import Platform
from app.resource.identity.local.identity import LocalIdentity
from app.setting._identity import LocalIdentitySetting


class TestLocalIdentityInit:
    def test_platform_is_fixed_to_local(self):
        identity = LocalIdentity(name="my_local_identity")
        assert identity.platform == Platform.LOCAL

    def test_missing_name_raises_type_error(self):
        with pytest.raises(TypeError):
            LocalIdentity()


class TestLocalIdentityFromSetting:
    def test_from_setting_copies_name(self):
        settings = LocalIdentitySetting(name="my_local_identity")
        identity = LocalIdentity.from_setting(settings)
        assert identity.name == "my_local_identity"

    def test_from_setting_returns_local_identity_instance(self):
        settings = LocalIdentitySetting(name="my_local_identity")
        identity = LocalIdentity.from_setting(settings)
        assert isinstance(identity, LocalIdentity)


class TestLocalIdentityDefault:
    def test_default_returns_local_identity_instance(self):
        identity = LocalIdentity.default()
        assert isinstance(identity, LocalIdentity)

    def test_default_name(self):
        identity = LocalIdentity.default()
        assert identity.name == "local_default_identity"

    def test_default_platform_is_local(self):
        identity = LocalIdentity.default()
        assert identity.platform == Platform.LOCAL

    def test_default_returns_new_instance_each_call(self):
        first = LocalIdentity.default()
        second = LocalIdentity.default()
        assert first is not second


class TestLocalIdentityDescribe:
    def test_describe_is_valid_json(self):
        identity = LocalIdentity(name="my_local_identity")
        result = json.loads(identity.describe())
        assert result["name"] == "my_local_identity"
