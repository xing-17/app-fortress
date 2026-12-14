from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from botocore.credentials import ReadOnlyCredentials
from botocore.exceptions import NoCredentialsError
from pydantic import ValidationError

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.platform import Platform
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.identity.aws.identitysecret import AWSIdentitySecret
from app.setting._identity import AWSIdentitySetting

_SECRET = "secretvalue-123456"
_TOKEN = "tokenvalue-654321"


@pytest.fixture(autouse=True)
def _clear_sessions():
    AWSIdentity._sessions.clear()
    yield
    AWSIdentity._sessions.clear()


class TestAWSIdentityInit:
    def test_default_type_is_chain(self):
        assert AWSIdentity(name="n").type == AWSIdentityType.CHAIN

    def test_default_keys_are_none(self):
        identity = AWSIdentity(name="n")
        assert identity.access_key_id is None
        assert identity.secret_access_key is None
        assert identity.session_token is None
        assert identity.region is None

    def test_explicit_values_are_kept(self):
        identity = AWSIdentity(
            name="n",
            type=AWSIdentityType.AK,
            access_key_id="AKIAEXAMPLE",
            secret_access_key=_SECRET,
            session_token=_TOKEN,
            region="us-east-1",
        )
        assert identity.access_key_id == "AKIAEXAMPLE"
        assert identity.secret_access_key == _SECRET
        assert identity.session_token == _TOKEN
        assert identity.region == "us-east-1"

    def test_platform_is_fixed_to_aws(self):
        assert AWSIdentity(name="n").platform == Platform.AWS

    def test_missing_name_raises_validation_error(self):
        with pytest.raises(ValidationError):
            AWSIdentity()


class TestAWSIdentityFromSetting:
    def test_copies_name_type_region_and_tags(self):
        setting = AWSIdentitySetting(
            name="n",
            type=AWSIdentityType.AK,
            access_key_id="AKIAEXAMPLE",
            secret_access_key=_SECRET,
            region="us-east-1",
            tags={"env": "test"},
        )
        identity = AWSIdentity.from_setting(setting)
        assert identity.name == "n"
        assert identity.type == AWSIdentityType.AK
        assert identity.region == "us-east-1"
        assert identity.tags["env"] == "test"

    def test_prefers_env_var_over_static_value(self, monkeypatch):
        monkeypatch.setenv("FORTRESS_TEST_AWS_KEY", "AKIAFROMENV")
        monkeypatch.setenv("FORTRESS_TEST_AWS_SECRET", "secretfromenv")
        monkeypatch.setenv("FORTRESS_TEST_AWS_TOKEN", "tokenfromenv")
        monkeypatch.setenv("FORTRESS_TEST_AWS_REGION", "eu-west-1")
        setting = AWSIdentitySetting(
            name="n",
            access_key_id="AKIAEXAMPLE",
            osenv_access_key_id="FORTRESS_TEST_AWS_KEY",
            osenv_secret_access_key="FORTRESS_TEST_AWS_SECRET",
            osenv_session_token="FORTRESS_TEST_AWS_TOKEN",
            osenv_region="FORTRESS_TEST_AWS_REGION",
        )
        identity = AWSIdentity.from_setting(setting)
        assert identity.access_key_id == "AKIAFROMENV"
        assert identity.secret_access_key == "secretfromenv"
        assert identity.session_token == "tokenfromenv"
        assert identity.region == "eu-west-1"

    def test_falls_back_to_static_value_when_env_var_unset(self, monkeypatch):
        monkeypatch.delenv("FORTRESS_TEST_AWS_UNSET", raising=False)
        setting = AWSIdentitySetting(
            name="n",
            access_key_id="AKIAEXAMPLE",
            osenv_access_key_id="FORTRESS_TEST_AWS_UNSET",
        )
        assert AWSIdentity.from_setting(setting).access_key_id == "AKIAEXAMPLE"

    def test_returns_aws_identity_instance(self):
        assert isinstance(AWSIdentity.from_setting(AWSIdentitySetting(name="n")), AWSIdentity)


class TestAWSIdentityDefault:
    def test_default_uses_chain_type_and_no_keys(self):
        identity = AWSIdentity.default()
        assert identity.type == AWSIdentityType.CHAIN
        assert identity.access_key_id is None
        assert identity.secret_access_key is None

    def test_default_name_and_tags(self):
        identity = AWSIdentity.default()
        assert identity.name == "aws_default_identity"
        assert identity.tags == {"platform": "aws"}

    def test_default_returns_new_instance_each_call(self):
        assert AWSIdentity.default() is not AWSIdentity.default()


class TestAWSIdentityDescribe:
    def test_masks_secrets_keeping_last_four_chars(self):
        identity = AWSIdentity(
            name="n",
            access_key_id="AKIAEXAMPLE",
            secret_access_key="secretvalue",
            session_token="tokenvalue",
        )
        result = json.loads(identity.describe())
        assert result["access_key_id"] == "*" * 7 + "MPLE"
        assert result["secret_access_key"] == "*" * 7 + "alue"
        assert result["session_token"] == "*" * 6 + "alue"

    def test_masks_short_value_entirely(self):
        result = json.loads(AWSIdentity(name="n", access_key_id="ab").describe())
        assert result["access_key_id"] == "**"

    def test_keeps_none_values_as_none(self):
        result = json.loads(AWSIdentity(name="n").describe())
        assert result["access_key_id"] is None
        assert result["secret_access_key"] is None
        assert result["session_token"] is None

    def test_does_not_mutate_original_instance(self):
        identity = AWSIdentity(name="n", secret_access_key="secretvalue")
        identity.describe()
        assert identity.secret_access_key == "secretvalue"


class TestAWSIdentitySha256:
    def test_same_content_yields_same_sha256(self):
        first = AWSIdentity(name="n", access_key_id="AKIA", secret_access_key=_SECRET)
        second = AWSIdentity(name="n", access_key_id="AKIA", secret_access_key=_SECRET)
        assert first.sha256() == second.sha256()

    def test_secrets_sharing_last_four_chars_do_not_collide(self):
        first = AWSIdentity(name="n", access_key_id="AKIA", secret_access_key="aaaa-1234")
        second = AWSIdentity(name="n", access_key_id="AKIA", secret_access_key="bbbb-1234")
        assert first.describe() == second.describe()
        assert first.sha256() != second.sha256()


class TestAWSIdentityGetSession:
    def test_ak_session_carries_static_credentials_and_region(self):
        identity = AWSIdentity(
            name="n",
            type=AWSIdentityType.AK,
            access_key_id="AKIAEXAMPLE",
            secret_access_key=_SECRET,
            session_token=_TOKEN,
            region="us-east-1",
        )
        session = identity.get_session()
        cred = session.get_credentials().get_frozen_credentials()
        assert cred.access_key == "AKIAEXAMPLE"
        assert cred.secret_key == _SECRET
        assert cred.token == _TOKEN
        assert session.region_name == "us-east-1"

    def test_ak_without_keys_raises_value_error(self):
        with pytest.raises(ValueError, match="Access key ID"):
            AWSIdentity(name="n", type=AWSIdentityType.AK).get_session()

    def test_ak_with_only_key_id_raises_value_error(self):
        with pytest.raises(ValueError):
            AWSIdentity(name="n", type=AWSIdentityType.AK, access_key_id="AKIA").get_session()

    def test_session_is_built_once_and_reused(self, monkeypatch):
        _built = MagicMock(return_value=MagicMock())
        monkeypatch.setattr(AWSIdentity, "_build_session", _built)
        identity = AWSIdentity(name="n")
        identity.get_session()
        identity.get_session()
        assert _built.call_count == 1

    def test_equal_identities_share_one_session(self, monkeypatch):
        _built = MagicMock(return_value=MagicMock())
        monkeypatch.setattr(AWSIdentity, "_build_session", _built)
        AWSIdentity(name="n").get_session()
        AWSIdentity(name="n").get_session()
        assert _built.call_count == 1

    def test_different_identities_get_separate_sessions(self, monkeypatch):
        _built = MagicMock(side_effect=lambda: MagicMock())
        monkeypatch.setattr(AWSIdentity, "_build_session", _built)
        AWSIdentity(name="a").get_session()
        AWSIdentity(name="b").get_session()
        assert _built.call_count == 2


class TestAWSIdentityGetClient:
    def _ak(self, **kwargs) -> AWSIdentity:
        return AWSIdentity(
            name="n",
            type=AWSIdentityType.AK,
            access_key_id="AKIAEXAMPLE",
            secret_access_key=_SECRET,
            **kwargs,
        )

    def test_builds_a_client_for_the_service_in_identity_region(self):
        client = self._ak(region="us-east-1").get_client("s3")
        assert client.meta.service_model.service_name == "s3"
        assert client.meta.region_name == "us-east-1"

    def test_explicit_region_overrides_identity_region(self):
        client = self._ak(region="us-east-1").get_client("sts", region="eu-west-1")
        assert client.meta.region_name == "eu-west-1"


class TestAWSIdentityGetCredential:
    def test_returns_frozen_credentials_of_the_session(self):
        identity = AWSIdentity(
            name="n",
            type=AWSIdentityType.AK,
            access_key_id="AKIAEXAMPLE",
            secret_access_key=_SECRET,
        )
        cred = identity.get_credential()
        assert isinstance(cred, ReadOnlyCredentials)
        assert cred.access_key == "AKIAEXAMPLE"

    def test_missing_credentials_raise_no_credentials_error(self, monkeypatch):
        _session = MagicMock()
        _session.get_credentials.return_value = None
        monkeypatch.setattr(AWSIdentity, "_build_session", MagicMock(return_value=_session))
        with pytest.raises(NoCredentialsError):
            AWSIdentity(name="n").get_credential()

    def test_refreshes_on_every_call_through_frozen_credentials(self, monkeypatch):
        _refreshable = MagicMock()
        _refreshable.get_frozen_credentials.side_effect = [
            ReadOnlyCredentials("AKIA1", _SECRET, _TOKEN),
            ReadOnlyCredentials("AKIA2", _SECRET, _TOKEN),
        ]
        _session = MagicMock()
        _session.get_credentials.return_value = _refreshable
        monkeypatch.setattr(AWSIdentity, "_build_session", MagicMock(return_value=_session))
        identity = AWSIdentity(name="n")
        assert identity.get_credential().access_key == "AKIA1"
        assert identity.get_credential().access_key == "AKIA2"


class TestAWSIdentityAsSecret:
    def _patch_credential(self, monkeypatch, *creds: ReadOnlyCredentials) -> None:
        monkeypatch.setattr(AWSIdentity, "get_credential", MagicMock(side_effect=list(creds)))

    def test_converts_credentials_into_aws_secret(self, monkeypatch):
        self._patch_credential(monkeypatch, ReadOnlyCredentials("AKIA", _SECRET, _TOKEN))
        secret = AWSIdentity(name="n").as_secret()
        assert isinstance(secret, AWSIdentitySecret)
        assert secret.access_key_id == "AKIA"
        assert secret.secret_access_key.get_secret_value() == _SECRET
        assert secret.session_token.get_secret_value() == _TOKEN

    def test_long_lived_key_has_no_session_token(self, monkeypatch):
        self._patch_credential(monkeypatch, ReadOnlyCredentials("AKIA", _SECRET, None))
        assert AWSIdentity(name="n").as_secret().session_token is None

    def test_every_call_produces_a_fresh_secret(self, monkeypatch):
        self._patch_credential(
            monkeypatch,
            ReadOnlyCredentials("AKIA1", _SECRET, _TOKEN),
            ReadOnlyCredentials("AKIA2", _SECRET, _TOKEN),
        )
        identity = AWSIdentity(name="n")
        assert identity.as_secret().access_key_id == "AKIA1"
        assert identity.as_secret().access_key_id == "AKIA2"
