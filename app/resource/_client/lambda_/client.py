from __future__ import annotations

import json
import threading
from collections import OrderedDict
from typing import Any

from botocore.client import BaseClient
from botocore.config import Config

from app.resource.identity.aws import AWSIdentity


class LambdaClient:
    """
    AWS Lambda client on boto3.

    Attributes:
    ----------
        client (BaseClient):
            Lazily created and cached boto3 Lambda client, credentials are refreshed by the identity's session

    Args:
    ----------
        region (str):
            Region of the function
        identity (AWSIdentity):
            AWS identity used to authenticate Lambda
        endpoint_url (str | None):
            Custom endpoint, default AWS
        timeout_seconds (float):
            Read timeout of an invocation in seconds, default 600

    Methods:
    ----------
        get_client(region, identity, endpoint_url=None, timeout_seconds=600.0) -> LambdaClient:
            Get or create an instance from the process-wide LRU cache.
        invoke(function_name, payload, qualifier="$LATEST") -> dict[str, Any]:
            Invoke the function synchronously. A function error is reported in the "error" field, not raised.
        reset() -> None:
            Clear the process-wide instance cache (for test isolation).

    Example:
    ----------
        >>> identity = AWSIdentity.default()
        >>> client = LambdaClient.get_client(region="us-east-1", identity=identity)
        >>> client.invoke("my-function", b'{"a": 1}')["body"]

    """

    _cache: OrderedDict[tuple[str, str | None, float, str], "LambdaClient"] = OrderedDict()
    _cache_lock = threading.RLock()
    _cache_max_size: int = 20

    @classmethod
    def get_client(
        cls,
        region: str,
        identity: AWSIdentity,
        endpoint_url: str | None = None,
        timeout_seconds: float = 600.0,
    ) -> "LambdaClient":
        _key = (region, endpoint_url, timeout_seconds, identity.sha256())
        with cls._cache_lock:
            _hit: LambdaClient | None = cls._cache.get(_key)
            if _hit is not None:
                cls._cache.move_to_end(_key)
                return _hit

            _instance: LambdaClient = LambdaClient(
                region=region,
                identity=identity,
                endpoint_url=endpoint_url,
                timeout_seconds=timeout_seconds,
            )
            cls._cache[_key] = _instance
            if len(cls._cache) > cls._cache_max_size:
                cls._cache.popitem(last=False)
            return _instance

    @classmethod
    def reset(cls) -> None:
        with cls._cache_lock:
            cls._cache.clear()

    def __init__(
        self,
        region: str,
        identity: AWSIdentity,
        endpoint_url: str | None = None,
        timeout_seconds: float = 600.0,
    ) -> None:
        self.region: str = region
        self.identity: AWSIdentity = identity
        self.endpoint_url: str | None = endpoint_url
        self.timeout_seconds: float = timeout_seconds
        self._client: BaseClient | None = None
        self._client_lock: threading.RLock = threading.RLock()

    @property
    def client(self) -> BaseClient:
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = self.identity.get_client(
                        "lambda",
                        region=self.region,
                        endpoint_url=self.endpoint_url,
                        config=Config(
                            read_timeout=self.timeout_seconds,
                            # A retried invoke would run a non-idempotent function twice
                            retries={"max_attempts": 0},
                        ),
                    )
        return self._client

    def invoke(
        self,
        function_name: str,
        payload: bytes,
        qualifier: str = "$LATEST",
    ) -> dict[str, Any]:
        _res: dict[str, Any] = self.client.invoke(
            FunctionName=function_name,
            InvocationType="RequestResponse",
            Qualifier=qualifier,
            Payload=payload,
        )
        if _res.get("Payload") is not None:
            _raw: bytes = _res["Payload"].read()
        else:
            _raw = b""
        try:
            _content: Any = json.loads(_raw) if _raw else {}
        except json.JSONDecodeError:
            _content = {}

        # FunctionError is set when the function raised
        # the payload then describes the error
        _error: str | None = None
        if _res.get("FunctionError"):
            _detail: Any = _content if isinstance(_content, dict) else {}
            _type: str = str(_detail.get("errorType") or _res["FunctionError"])
            _message: str = str(_detail.get("errorMessage") or "")
            _error = f"{_type}: {_message}" if _message else _type
            _content = {}

        return {
            "request_id": _res.get("ResponseMetadata", {}).get("RequestId"),
            "status_code": _res.get("StatusCode"),
            "body": _content,
            "error": _error,
        }
