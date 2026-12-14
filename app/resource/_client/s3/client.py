from __future__ import annotations

import threading
from collections import OrderedDict, deque
from datetime import datetime
from fnmatch import fnmatchcase
from typing import Any
from urllib.parse import urlparse

from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import ClientError

from app.internal.util.clock import IClock
from app.resource.identity.aws import AWSIdentity

# Codes S3 reports for a missing key, HEAD has no body and only reports the status
_NOT_FOUND_CODES: frozenset[str] = frozenset({"NoSuchKey", "404", "NotFound"})


class S3Client:
    """
    Amazon S3 client on boto3.

    Attributes:
    ----------
        client (BaseClient):
            Lazily created and cached boto3 S3 client, credentials are refreshed by the identity's session

    Args:
    ----------
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        identity (AWSIdentity):
            AWS identity used to authenticate S3
        endpoint_url (str | None):
            Custom endpoint for S3-compatible services, default AWS
        connect_timeout (float):
            Connect timeout in seconds, also used as the read timeout, default 120

    Methods:
    ----------
        resolve_endpoint(region, endpoint_url=None) -> str:
            Resolve the endpoint host(:port) the DuckDB S3 secret expects, without scheme.
        resolve_use_ssl(endpoint_url=None) -> bool:
            Whether the endpoint is reached over TLS.
        resolve_url_style(bucket, endpoint_url=None) -> str:
            "vhost" for AWS buckets with a DNS-safe name, "path" otherwise.
        get_client(bucket, region, identity, endpoint_url=None, connect_timeout=120.0) -> S3Client:
            Get or create an instance from the process-wide LRU cache.
        write_bytes(key, data) -> None:
            Write raw bytes to the object at key.
        read_bytes(key) -> bytes:
            Read raw bytes of the object at key; raises FileNotFoundError when the key does not exist.
        list_objects(prefix="", pattern=None, since=None, until=None, recursive=True) -> list[dict[str, Any]]:
            List object metadata under the prefix, all pages, filtered by glob pattern and modified time.
        list_folders(prefix="", pattern=None, recursive=True) -> list[dict[str, Any]]:
            List "folders" (common prefixes) under the prefix, recursive controls descending.
        get_object(key) -> dict[str, Any]:
            Get metadata of one object; raises FileNotFoundError when the key does not exist.
        delete_object(key) -> None:
            Delete the object at key (S3 does not fail on a missing key).
        reset() -> None:
            Clear the process-wide instance cache (for test isolation).

    Example:
    ----------
        >>> identity = AWSIdentity.default()
        >>> client = S3Client.get_client(bucket="my-bucket", region="us-east-1", identity=identity)
        >>> client.write_bytes("path/to/key", b"hello world")

    """

    _cache: OrderedDict[tuple[str, str, str | None, float, str], "S3Client"] = OrderedDict()
    _cache_lock = threading.RLock()
    _cache_max_size: int = 20

    @classmethod
    def get_client(
        cls,
        bucket: str,
        region: str,
        identity: AWSIdentity,
        endpoint_url: str | None = None,
        connect_timeout: float = 120.0,
    ) -> "S3Client":
        _key = (bucket, region, endpoint_url, connect_timeout, identity.sha256())
        with cls._cache_lock:
            _hit: S3Client | None = cls._cache.get(_key)
            if _hit is not None:
                cls._cache.move_to_end(_key)
                return _hit

            _instance: S3Client = S3Client(
                bucket=bucket,
                region=region,
                identity=identity,
                endpoint_url=endpoint_url,
                connect_timeout=connect_timeout,
            )
            cls._cache[_key] = _instance
            if len(cls._cache) > cls._cache_max_size:
                cls._cache.popitem(last=False)
            return _instance

    def __init__(
        self,
        bucket: str,
        region: str,
        identity: AWSIdentity,
        endpoint_url: str | None = None,
        connect_timeout: float = 120.0,
    ) -> None:
        self.bucket: str = bucket
        self.region: str = region
        self.identity: AWSIdentity = identity
        self.endpoint_url: str | None = endpoint_url
        self.connect_timeout: float = connect_timeout
        self._client: BaseClient | None = None
        self._client_lock: threading.RLock = threading.RLock()

    @staticmethod
    def resolve_endpoint(
        region: str,
        endpoint_url: str | None = None,
    ) -> str:
        if endpoint_url:
            _parsed = urlparse(endpoint_url if "//" in endpoint_url else f"//{endpoint_url}")
            return _parsed.netloc
        return f"s3.{region}.amazonaws.com"

    @staticmethod
    def resolve_use_ssl(
        endpoint_url: str | None = None,
    ) -> bool:
        if endpoint_url and endpoint_url.startswith("http://"):
            return False
        return True

    @staticmethod
    def resolve_url_style(
        bucket: str,
        endpoint_url: str | None = None,
    ) -> str:
        # A dotted bucket breaks the wildcard TLS certificate in vhost style, custom endpoints rarely do vhost
        if endpoint_url or "." in bucket:
            return "path"
        return "vhost"

    @property
    def client(self) -> BaseClient:
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = self.identity.get_client(
                        "s3",
                        region=self.region,
                        endpoint_url=self.endpoint_url,
                        config=Config(
                            connect_timeout=self.connect_timeout,
                            read_timeout=self.connect_timeout,
                        ),
                    )
        return self._client

    @staticmethod
    def _is_not_found(error: ClientError) -> bool:
        return error.response.get("Error", {}).get("Code") in _NOT_FOUND_CODES

    @staticmethod
    def _unquote_etag(etag: str | None) -> str | None:
        return etag.strip('"') if etag else None

    def write_bytes(
        self,
        key: str,
        data: bytes,
    ) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
        )

    def read_bytes(
        self,
        key: str,
    ) -> bytes:
        try:
            _response: dict[str, Any] = self.client.get_object(
                Bucket=self.bucket,
                Key=key,
            )
            return _response["Body"].read()
        except ClientError as e:
            if self._is_not_found(e):
                raise FileNotFoundError(key) from e
            raise

    def list_objects(
        self,
        prefix: str = "",
        pattern: str | None = None,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
        recursive: bool = True,
    ) -> list[dict[str, Any]]:
        _om_list: list[dict[str, Any]] = []
        if isinstance(since, datetime):
            since = IClock.from_datetime(since, timezone="UTC").timestamp()
        if isinstance(until, datetime):
            until = IClock.from_datetime(until, timezone="UTC").timestamp()
        _kwargs: dict[str, Any] = {"Bucket": self.bucket, "Prefix": prefix}
        if not recursive:
            _kwargs["Delimiter"] = "/"
        _paginator = self.client.get_paginator("list_objects_v2")
        for _page in _paginator.paginate(**_kwargs):
            for _content in _page.get("Contents", []):
                _key: str = _content["Key"]
                if pattern and not fnmatchcase(_key, pattern):
                    continue
                _lmdt: datetime | None = _content.get("LastModified")
                _lmts: float | None = _lmdt.timestamp() if isinstance(_lmdt, datetime) else None
                if since is not None and _lmts is not None and _lmts < since:
                    continue
                if until is not None and _lmts is not None and _lmts > until:
                    continue
                _om_list.append(
                    {
                        "bucket": self.bucket,
                        "key": _key,
                        "etag": self._unquote_etag(_content.get("ETag")),
                        "last_modified": _lmts,
                        "size": _content.get("Size"),
                        "storage_class": _content.get("StorageClass"),
                    }
                )
        return sorted(_om_list, key=lambda x: x["key"])

    def list_folders(
        self,
        prefix: str = "",
        pattern: str | None = None,
        recursive: bool = True,
    ) -> list[dict[str, Any]]:
        _fm_list: list[dict[str, Any]] = []
        _queue: deque[str] = deque([prefix])
        while _queue:
            _cur_prefix: str = _queue.popleft()
            _paginator = self.client.get_paginator("list_objects_v2")
            for _page in _paginator.paginate(Bucket=self.bucket, Prefix=_cur_prefix, Delimiter="/"):
                for _cp in _page.get("CommonPrefixes", []):
                    _cp_prefix: str = _cp["Prefix"]
                    if not pattern or fnmatchcase(_cp_prefix, pattern):
                        _fm_list.append({"bucket": self.bucket, "prefix": _cp_prefix})
                    if recursive:
                        _queue.append(_cp_prefix)
        return sorted(_fm_list, key=lambda x: x["prefix"])

    def get_object(
        self,
        key: str,
    ) -> dict[str, Any]:
        try:
            _response: dict[str, Any] = self.client.head_object(
                Bucket=self.bucket,
                Key=key,
            )
        except ClientError as e:
            if self._is_not_found(e):
                raise FileNotFoundError(key) from e
            raise
        _lmdt: datetime | None = _response.get("LastModified")
        return {
            "bucket": self.bucket,
            "key": key,
            "etag": self._unquote_etag(_response.get("ETag")),
            "last_modified": _lmdt.timestamp() if isinstance(_lmdt, datetime) else None,
            "size": _response.get("ContentLength"),
            "storage_class": _response.get("StorageClass"),
        }

    def delete_object(
        self,
        key: str,
    ) -> None:
        self.client.delete_object(
            Bucket=self.bucket,
            Key=key,
        )

    @classmethod
    def reset(cls) -> None:
        with cls._cache_lock:
            cls._cache = OrderedDict()
