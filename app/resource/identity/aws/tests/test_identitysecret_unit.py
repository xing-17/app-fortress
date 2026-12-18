from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from app.internal.constant.platform import Platform
from app.resource.identity.aws.identitysecret import AWSIdentitySecret

_SECRET = "secretvalue-123456"
_TOKEN = "tokenvalue-654321"


class TestAWSIdentitySecret:
    def test_platform_is_fixed_to_aws(self):
        _secret = AWSIdentitySecret(access_key_id="AKIA", secret_access_key=_SECRET)
        assert _secret.platform == Platform.AWS

    def test_missing_secret_raises_type_error(self):
        with pytest.raises(TypeError):
            AWSIdentitySecret(access_key_id="AKIA")

    def test_session_token_defaults_to_none(self):
        _secret = AWSIdentitySecret(access_key_id="AKIA", secret_access_key=_SECRET)
        assert _secret.session_token is None

    def test_values_are_readable_as_plain_strings(self):
        _secret = AWSIdentitySecret(
            access_key_id="AKIA",
            secret_access_key=_SECRET,
            session_token=_TOKEN,
        )
        assert _secret.secret_access_key == _SECRET
        assert _secret.session_token == _TOKEN

    def test_instance_is_frozen(self):
        _secret = AWSIdentitySecret(access_key_id="AKIA", secret_access_key=_SECRET)
        with pytest.raises(FrozenInstanceError):
            _secret.access_key_id = "other"

    def test_values_do_not_leak_through_repr_export_or_describe(self):
        _secret = AWSIdentitySecret(
            access_key_id="AKIA",
            secret_access_key=_SECRET,
            session_token=_TOKEN,
        )
        _texts = [
            repr(_secret),
            str(_secret),
            _secret.describe(),
            str(_secret.export()),
        ]
        for _text in _texts:
            assert _SECRET not in _text
            assert _TOKEN not in _text
