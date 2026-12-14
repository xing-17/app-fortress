from __future__ import annotations

import json
import threading
from typing import Any, ClassVar

from pydantic import Field, model_validator

from app.internal.constant.platform import Platform
from app.internal.constant.storesystem import StoreSystem
from app.internal.util.clock import IClock
from app.internal.util.frn import IFrn
from app.internal.util.prefix import IPrefix
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws import AWSIdentity
from app.resource.store._common._table import BaseTable


class S3StoreTable(BaseTable):
    """
    S3 store table backed by a single JSON object directly under its parent database prefix.

    Attributes:
    ----------
        storesystem (StoreSystem):
            Store system type, fixed as S3.
        platform (Platform):
            Store platform type, fixed as AWS.
        client (S3Client):
            S3 client resolved and cached by bucket/region/identity/endpoint_url.

    Args:
    ----------
        name (str):
            Table name, single path segment
        ttl_hours (float | None):
            Default TTL in hours for keys written to this table
        max_items (int | None):
            Maximum number of keys kept in this table; oldest by written_at are dropped on write, None means unlimited
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        key (str):
            Table object key, derived from the parent database prefix and name
        endpoint_url (str | None):
            Custom endpoint for S3-compatible services, default AWS
        identity (AWSIdentity):
            AWS identity associated with the table
        tags (dict[str, str]):
            Table tags

    Methods:
    ----------
        write(key: str, data: Any, strict: bool = False) -> None:
            Upsert data for key, wrapped in a {data, key, written_at, ttl} envelope.
        write_batch(items: dict[str, dict[str, Any]], strict: bool = False) -> None:
            Upsert several keys with one read-modify-write of the object.
        read(key: str | None = None, strict: bool = False) -> Any:
            Read the unwrapped data for key, or all unwrapped data if key is None.
        delete(key: str, strict: bool = False) -> None:
            Delete a key's value; raises KeyError if missing and strict is True.
        expire() -> None:
            Permanently remove all keys whose TTL has elapsed; must be called explicitly.

    """

    # Enforced public class variables
    storesystem: ClassVar[StoreSystem] = StoreSystem.S3
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced private class variables
    # Lock registry keyed by (bucket, region, key), shared by every instance pointing at the same object.
    _locks: ClassVar[dict[tuple[str, str, str], threading.RLock]] = {}
    _locks_guard: ClassVar[threading.RLock] = threading.RLock()

    # Enforced instance variables
    # [Inherited] name: str
    # [Inherited] tags: dict[str, str]
    bucket: str = Field(
        ...,
        description="[NoOps] S3 bucket name",
    )
    region: str = Field(
        ...,
        description="[NoOps] S3 bucket region",
    )
    key: str = Field(
        ...,
        description="[NoOps] Table object key, derived from the parent database prefix and name",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[NoOps] Custom endpoint for S3-compatible services, default AWS",
    )
    identity: AWSIdentity = Field(
        ...,
        description="[NoOps] AWS identity associated with the table",
    )

    @property
    def _lock(self) -> threading.RLock:
        _resource_key = (self.bucket, self.region, self.key)
        with self._locks_guard:
            _lock = self._locks.get(_resource_key)
            if _lock is None:
                _lock = threading.RLock()
                self._locks[_resource_key] = _lock
            return _lock

    @model_validator(mode="after")
    def _derive_key(self) -> "S3StoreTable":
        IPrefix.validate_key(self.key)
        return self

    @model_validator(mode="after")
    def _derive_identity(self) -> "S3StoreTable":
        _identity: BaseIdentity = GlobalIdentities.resolve(
            value=self.identity,
            default=AWSIdentity.default(),
            platform=Platform.AWS,
        )
        object.__setattr__(self, "identity", _identity)
        return self

    @property
    def frn(self) -> str:
        return IFrn.resolve(
            [
                "store",
                "database",
                "table",
                f"platform={self.platform}",
                f"storesystem={self.storesystem}",
                f"bucket={self.bucket}",
                f"key={self.key}",
            ]
        )

    @property
    def client(self) -> S3Client:
        return S3Client.get_client(
            bucket=self.bucket,
            region=self.region,
            identity=self.identity,
            endpoint_url=self.endpoint_url,
        )

    def _dump(
        self,
        content: dict[str, Any],
    ) -> None:
        _stringfied: str = json.dumps(content, ensure_ascii=False)
        self.client.write_bytes(self.key, _stringfied.encode("utf-8"))

    def write(
        self,
        key: str,
        data: Any,
        strict: bool = False,
    ) -> None:
        with self._lock:
            try:
                _content = self._load_content(strict=True)
            except Exception as e:
                self._handle_io_error(exception=e, strict=strict)
                return
            _content[key] = self._wrap(key=key, data=data)
            self._evict(_content)
            try:
                self._dump(_content)
            except Exception as e:
                self._handle_io_error(exception=e, strict=strict)

    def write_batch(
        self,
        items: dict[str, dict[str, Any]],
        strict: bool = False,
    ) -> None:
        with self._lock:
            try:
                _content = self._load_content(strict=True)
            except Exception as e:
                self._handle_io_error(exception=e, strict=strict)
                return
            for key, data in items.items():
                _content[key] = self._wrap(key=key, data=data)
            self._evict(_content)
            try:
                self._dump(_content)
            except Exception as e:
                self._handle_io_error(exception=e, strict=strict)

    def read(
        self,
        key: str | None = None,
        strict: bool = False,
    ) -> Any:
        with self._lock:
            _content = self._load_content(strict=strict)
            if key is None:
                return {_k: _v.get("data") for _k, _v in _content.items()}
            else:
                _envelope = _content.get(key)
                return _envelope.get("data") if _envelope is not None else None

    def delete(
        self,
        key: str,
        strict: bool = False,
    ) -> None:
        with self._lock:
            try:
                _content = self._load_content(strict=True)
            except Exception as e:
                self._handle_io_error(exception=e, strict=strict)
                return
            if key in _content:
                try:
                    del _content[key]
                    self._dump(_content)
                except Exception as e:
                    self._handle_io_error(exception=e, strict=strict)
            else:
                _error: KeyError = KeyError(f"Key {key} does not exist")
                self._handle_io_error(exception=_error, strict=strict)

    def expire(self) -> None:
        with self._lock:
            # Strict load: a corrupted object must raise, never be silently wiped by the rewrite below.
            _content: dict[str, Any] = self._load_content(strict=True)
            _now: float = IClock.current_timestamp(timezone="UTC")
            _filtered: dict[str, Any] = {}
            for _k, _v in _content.items():
                if not self._is_expired(_v, _now):
                    _filtered[_k] = _v
            if len(_filtered) == len(_content):
                return
            self._dump(_filtered)

    def _load_content(
        self,
        strict: bool = False,
    ) -> dict[str, Any]:
        try:
            _bytes: bytes = self.client.read_bytes(self.key)
            return json.loads(_bytes)
        except FileNotFoundError:
            return {}
        except Exception as e:
            self._handle_io_error(exception=e, strict=strict)
            return {}
