from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.resource._client.glue.client import GlueClient
from app.resource.identity.aws.identity import AWSIdentity

_REGION = "us-east-1"


def _make_identity(name: str = "my-identity") -> AWSIdentity:
    return AWSIdentity(
        name=name,
        type=AWSIdentityType.AK,
        access_key_id="testing",
        secret_access_key="testing",
        region=_REGION,
    )


@pytest.fixture(autouse=True)
def _reset_state():
    GlueClient.reset()
    AWSIdentity._sessions.clear()
    yield
    GlueClient.reset()
    AWSIdentity._sessions.clear()


class TestGetClient:
    def test_same_arguments_return_same_instance(self):
        _identity = _make_identity()
        assert GlueClient.get_client(_REGION, _identity) is GlueClient.get_client(_REGION, _identity)

    @pytest.mark.parametrize("other", [{"region": "eu-west-1"}, {"endpoint_url": "http://x"}])
    def test_different_arguments_return_different_instances(self, other):
        _args = {"region": _REGION, "identity": _make_identity()}
        assert GlueClient.get_client(**_args) is not GlueClient.get_client(**{**_args, **other})

    def test_cache_evicts_least_recently_used(self, monkeypatch):
        monkeypatch.setattr(GlueClient, "_cache_max_size", 2)
        _identity = _make_identity()
        _first = GlueClient.get_client("r1", _identity)
        GlueClient.get_client("r2", _identity)
        GlueClient.get_client("r3", _identity)
        assert GlueClient.get_client("r1", _identity) is not _first


class TestClientProperty:
    def test_builds_boto3_glue_client_once(self):
        _client = GlueClient(region=_REGION, identity=_make_identity())
        assert _client._client is None
        _first = _client.client
        assert _first.meta.service_model.service_name == "glue"
        assert _client.client is _first

    def test_start_is_never_retried(self):
        _client = GlueClient(region=_REGION, identity=_make_identity())
        assert _client.client.meta.config.retries["total_max_attempts"] == 1


class TestJobRun:
    def _client_with(self, **replies):
        _client = GlueClient(region=_REGION, identity=_make_identity())
        _boto = MagicMock()
        for _name, _reply in replies.items():
            getattr(_boto, _name).return_value = _reply
        _client._client = _boto
        return _client, _boto

    def test_start_job_run_returns_the_id(self):
        _client, _boto = self._client_with(start_job_run={"JobRunId": "jr_1"})
        assert _client.start_job_run("job", {"--payload": "{}"}) == "jr_1"
        _boto.start_job_run.assert_called_once_with(JobName="job", Arguments={"--payload": "{}"})

    def test_get_job_run_summarises_the_run(self):
        _client, _boto = self._client_with(
            get_job_run={"JobRun": {"JobRunState": "FAILED", "ErrorMessage": "boom", "ExecutionTime": 12}}
        )
        assert _client.get_job_run("job", "jr_1") == {
            "run_id": "jr_1",
            "state": "FAILED",
            "error": "boom",
            "execution_seconds": 12,
        }
        _boto.get_job_run.assert_called_once_with(JobName="job", RunId="jr_1")

    def test_get_job_run_without_error(self):
        _client, _ = self._client_with(get_job_run={"JobRun": {"JobRunState": "RUNNING"}})
        _info = _client.get_job_run("job", "jr_1")
        assert (_info["state"], _info["error"], _info["execution_seconds"]) == ("RUNNING", None, None)
