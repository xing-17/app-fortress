from __future__ import annotations

import io
import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.resource._client.lambda_.client import LambdaClient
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


def _response(
    body: Any = None,
    *,
    raw: bytes | None = None,
    function_error: str | None = None,
    status_code: int = 200,
) -> dict[str, Any]:
    _raw = raw if raw is not None else json.dumps({} if body is None else body).encode()
    _res: dict[str, Any] = {
        "StatusCode": status_code,
        "Payload": io.BytesIO(_raw),
        "ResponseMetadata": {"RequestId": "req-1"},
    }
    if function_error:
        _res["FunctionError"] = function_error
    return _res


def _client_with(response: dict[str, Any]) -> tuple[LambdaClient, MagicMock]:
    _client = LambdaClient(region=_REGION, identity=_make_identity())
    _boto = MagicMock()
    _boto.invoke.return_value = response
    _client._client = _boto
    return _client, _boto


@pytest.fixture(autouse=True)
def _reset_state():
    LambdaClient.reset()
    AWSIdentity._sessions.clear()
    yield
    LambdaClient.reset()
    AWSIdentity._sessions.clear()


class TestLambdaClientInit:
    def test_stores_arguments(self):
        identity = _make_identity()
        client = LambdaClient(region=_REGION, identity=identity, endpoint_url="http://x", timeout_seconds=5.0)
        assert client.region == _REGION
        assert client.identity is identity
        assert client.endpoint_url == "http://x"
        assert client.timeout_seconds == 5.0

    def test_defaults(self):
        client = LambdaClient(region=_REGION, identity=_make_identity())
        assert client.endpoint_url is None
        assert client.timeout_seconds == 600.0

    def test_boto_client_is_not_created_eagerly(self):
        assert LambdaClient(region=_REGION, identity=_make_identity())._client is None


class TestLambdaClientGetClient:
    def test_same_arguments_return_same_instance(self):
        identity = _make_identity()
        assert LambdaClient.get_client(_REGION, identity) is LambdaClient.get_client(_REGION, identity)

    def test_equal_identities_share_one_instance(self):
        assert LambdaClient.get_client(_REGION, _make_identity()) is LambdaClient.get_client(_REGION, _make_identity())

    @pytest.mark.parametrize(
        "other",
        [{"region": "eu-west-1"}, {"endpoint_url": "http://x"}, {"timeout_seconds": 5.0}],
    )
    def test_different_arguments_return_different_instances(self, other):
        _args = {"region": _REGION, "identity": _make_identity()}
        assert LambdaClient.get_client(**_args) is not LambdaClient.get_client(**{**_args, **other})

    def test_different_identity_returns_different_instance(self):
        assert LambdaClient.get_client(_REGION, _make_identity("a")) is not LambdaClient.get_client(
            _REGION, _make_identity("b")
        )

    def test_cache_evicts_least_recently_used(self, monkeypatch):
        monkeypatch.setattr(LambdaClient, "_cache_max_size", 2)
        identity = _make_identity()
        first = LambdaClient.get_client("r1", identity)
        LambdaClient.get_client("r2", identity)
        LambdaClient.get_client("r3", identity)
        assert LambdaClient.get_client("r1", identity) is not first

    def test_reset_clears_cache(self):
        identity = _make_identity()
        first = LambdaClient.get_client(_REGION, identity)
        LambdaClient.reset()
        assert LambdaClient.get_client(_REGION, identity) is not first


class TestLambdaClientClientProperty:
    def test_builds_boto3_lambda_client_once(self):
        client = LambdaClient(region=_REGION, identity=_make_identity())
        first = client.client
        assert first.meta.service_model.service_name == "lambda"
        assert first.meta.region_name == _REGION
        assert client.client is first

    def test_read_timeout_is_applied(self):
        client = LambdaClient(region=_REGION, identity=_make_identity(), timeout_seconds=7.0)
        assert client.client.meta.config.read_timeout == 7.0

    def test_invocations_are_never_retried(self):
        client = LambdaClient(region=_REGION, identity=_make_identity())
        assert client.client.meta.config.retries["total_max_attempts"] == 1

    def test_custom_endpoint_is_applied(self):
        client = LambdaClient(region=_REGION, identity=_make_identity(), endpoint_url="http://127.0.0.1:5000")
        assert client.client.meta.endpoint_url == "http://127.0.0.1:5000"


class TestLambdaClientInvoke:
    def test_sends_a_synchronous_invoke_with_payload_and_qualifier(self):
        client, boto = _client_with(_response({"ok": True}))
        client.invoke("my-fn", b'{"a": 1}', qualifier="prod")
        boto.invoke.assert_called_once_with(
            FunctionName="my-fn",
            InvocationType="RequestResponse",
            Qualifier="prod",
            Payload=b'{"a": 1}',
        )

    def test_default_qualifier_is_latest(self):
        client, boto = _client_with(_response())
        client.invoke("my-fn", b"{}")
        assert boto.invoke.call_args.kwargs["Qualifier"] == "$LATEST"

    def test_returns_parsed_body_and_metadata(self):
        client, _ = _client_with(_response({"rows": 3}))
        assert client.invoke("my-fn", b"{}") == {
            "request_id": "req-1",
            "status_code": 200,
            "body": {"rows": 3},
            "error": None,
        }

    def test_empty_payload_yields_empty_body(self):
        client, _ = _client_with(_response(raw=b""))
        assert client.invoke("my-fn", b"{}")["body"] == {}

    def test_non_json_payload_yields_empty_body(self):
        client, _ = _client_with(_response(raw=b"not json"))
        assert client.invoke("my-fn", b"{}")["body"] == {}

    def test_missing_payload_yields_empty_body(self):
        _res = _response()
        del _res["Payload"]
        client, _ = _client_with(_res)
        assert client.invoke("my-fn", b"{}")["body"] == {}

    def test_function_error_is_reported_not_raised(self):
        client, _ = _client_with(
            _response({"errorType": "ValueError", "errorMessage": "bad input"}, function_error="Unhandled")
        )
        _res = client.invoke("my-fn", b"{}")
        assert _res["error"] == "ValueError: bad input"
        assert _res["body"] == {}

    def test_function_error_without_details_falls_back_to_the_kind(self):
        client, _ = _client_with(_response(raw=b"", function_error="Handled"))
        assert client.invoke("my-fn", b"{}")["error"] == "Handled"

    def test_function_error_with_non_object_payload_falls_back_to_the_kind(self):
        client, _ = _client_with(_response(["x"], function_error="Unhandled"))
        assert client.invoke("my-fn", b"{}")["error"] == "Unhandled"

    def test_api_errors_propagate(self):
        client, boto = _client_with(_response())
        boto.invoke.side_effect = RuntimeError("AccessDenied")
        with pytest.raises(RuntimeError):
            client.invoke("my-fn", b"{}")
