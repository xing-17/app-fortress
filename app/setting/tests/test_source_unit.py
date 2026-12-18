from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from app.internal.constant.sourceprovider import SourceProvider
from app.setting import (
    ABSSourceSetting,
    NSWVGSourceSetting,
    TushareSourceSetting,
    UnionSourceSetting,
)

_BASE = {"name": "s"}


class TestUnionSourceSetting:
    def test_dispatches_on_provider(self):
        _adapter = TypeAdapter(UnionSourceSetting)
        assert isinstance(_adapter.validate_python({**_BASE, "provider": "abs"}), ABSSourceSetting)
        assert isinstance(_adapter.validate_python({**_BASE, "provider": "nswvg"}), NSWVGSourceSetting)
        assert isinstance(_adapter.validate_python({**_BASE, "provider": "tushare", "key": "k"}), TushareSourceSetting)

    def test_unknown_provider_is_rejected(self):
        with pytest.raises(ValidationError):
            TypeAdapter(UnionSourceSetting).validate_python({**_BASE, "provider": "unknown"})

    def test_missing_provider_is_rejected(self):
        with pytest.raises(ValidationError):
            TypeAdapter(UnionSourceSetting).validate_python(_BASE)


class TestAbstractSourceBehavior:
    @pytest.mark.parametrize(
        ("cls", "provider"),
        [
            (ABSSourceSetting, SourceProvider.ABS),
            (NSWVGSourceSetting, SourceProvider.NSWVG),
        ],
    )
    def test_provider_is_fixed(self, cls, provider):
        assert cls(**_BASE).provider == provider
        with pytest.raises(ValidationError):
            cls(**_BASE, provider="tushare")

    def test_defaults(self):
        _s = ABSSourceSetting(**_BASE)
        assert _s.description == ""


class TestTushareSourceSetting:
    def test_defaults(self):
        _s = TushareSourceSetting(**_BASE, key="k")
        assert _s.provider == SourceProvider.TUSHARE
        assert _s.session_ttl_hours == 0.5

    def test_requires_key(self):
        with pytest.raises(ValidationError):
            TushareSourceSetting(**_BASE)

    @pytest.mark.parametrize("value", [0, -1, -0.5])
    def test_session_ttl_hours_must_be_positive(self, value):
        with pytest.raises(ValidationError):
            TushareSourceSetting(**_BASE, key="k", session_ttl_hours=value)

    def test_session_ttl_hours_accepts_custom_value(self):
        assert TushareSourceSetting(**_BASE, key="k", session_ttl_hours=2).session_ttl_hours == 2
