from __future__ import annotations

from enum import StrEnum

import pytest

from app.internal.constant.awsidentitytype import AWSIdentityType


class TestAWSIdentityTypeValues:
    def test_chain_value(self):
        assert AWSIdentityType.CHAIN == "chain"

    def test_ak_value(self):
        assert AWSIdentityType.AK == "ak"

    def test_members_count(self):
        assert len(AWSIdentityType) == 2


class TestAWSIdentityTypeBehaviour:
    def test_is_str_enum(self):
        assert issubclass(AWSIdentityType, StrEnum)

    def test_lookup_by_value(self):
        assert AWSIdentityType("chain") is AWSIdentityType.CHAIN

    def test_invalid_value_raises(self):
        with pytest.raises(ValueError):
            AWSIdentityType("invalid")
