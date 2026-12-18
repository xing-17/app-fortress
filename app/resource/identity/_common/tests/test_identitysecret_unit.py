from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import pytest

from app.internal.constant.platform import Platform
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity._common._identitysecret import BaseIdentitySecret


@dataclass(kw_only=True, frozen=True)
class _ConcreteSecret(BaseIdentitySecret):
    platform: ClassVar[Platform] = Platform.LOCAL


class TestBaseSecret:
    def test_platform_comes_from_subclass(self):
        assert _ConcreteSecret().platform == Platform.LOCAL

    def test_unknown_field_is_rejected(self):
        with pytest.raises(TypeError):
            _ConcreteSecret(unknown="x")

    def test_identity_must_implement_as_secret(self):
        @dataclass(kw_only=True)
        class _NoSecretIdentity(BaseIdentity):
            platform: ClassVar[Platform] = Platform.LOCAL

            @classmethod
            def from_setting(cls, setting):
                return cls(name=setting.name)

            @classmethod
            def default(cls):
                return cls(name="x")

        with pytest.raises(TypeError):
            _NoSecretIdentity(name="x")
