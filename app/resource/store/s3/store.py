from __future__ import annotations

import posixpath
from pathlib import PurePosixPath
from typing import ClassVar

from pydantic import Field, model_validator

from app.internal.constant.platform import Platform
from app.internal.constant.storesystem import StoreSystem
from app.internal.util.prefix import IPrefix
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws import AWSIdentity
from app.resource.store._common._store import BaseStore
from app.resource.store.s3.database import S3StoreDatabase
from app.resource.store.s3.table import S3StoreTable
from app.setting._identity import AbstractIdentitySetting
from app.setting._store import S3StoreSetting


class S3Store(BaseStore):
    """
    S3 store backed by Amazon S3.

    Attributes:
    ----------
        storesystem (StoreSystem):
            Store system type, fixed as S3.
        platform (Platform):
            Store platform type, fixed as AWS.
        uri (str):
            Store location, formatted as s3://<bucket>/<prefix>.
        client (S3Client):
            S3 client resolved and cached by bucket/region/identity/endpoint_url.

    Args:
    ----------
        name (str):
            Store name
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        prefix (str | None):
            S3 key prefix, default store
        endpoint_url (str | None):
            Custom endpoint for S3-compatible services, default AWS
        identity (AWSIdentity | AbstractIdentitySetting | str | None):
            AWS identity associated with the S3 store
        tags (dict[str, str]):
            Store tags

    Methods:
    ----------
        from_setting(cls, setting: S3StoreSetting) -> S3Store:
            Create an S3Store instance from an S3StoreSetting object.
        list_databases() -> list[S3StoreDatabase]:
            Enumerate databases that currently exist under the store prefix.
        database(name: str) -> S3StoreDatabase:
            Only entry point for building a database under this store.
        table(database: str, name: str, ttl_hours: float | None = None, max_items: int | None = None) -> S3StoreTable:
            Only entry point for building a table under a database of this store.

    Example:
    ----------
        >>> from app.resource.store.s3.store import S3Store
        >>> store = S3Store(name="my_store", bucket="my-bucket", region="us-east-1")
        >>> store.uri
        's3://my-bucket/store'

    """

    # Enforced public class variables
    storesystem: ClassVar[StoreSystem] = StoreSystem.S3
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    # [Inherited] name: str
    # [Inherited] tags: dict[str, str]
    bucket: str = Field(
        ...,
        description="[Required] S3 bucket name",
    )
    region: str = Field(
        ...,
        description="[Required] S3 bucket region",
    )
    prefix: str | None = Field(
        default=None,
        description="[Optional] S3 key prefix",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[Optional] Custom endpoint for S3-compatible services, default AWS",
    )
    identity: AWSIdentity | AbstractIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] AWS identity associated with the S3 store",
    )

    # Class-level attributes
    default_prefix: ClassVar[str] = "store"

    @model_validator(mode="after")
    def _derive_prefix(self) -> "S3Store":
        _p = IPrefix.resolve(
            value=self.prefix,
            default=self.default_prefix,
        )
        object.__setattr__(self, "prefix", _p)
        return self

    @model_validator(mode="after")
    def _derive_identity(self) -> "S3Store":
        _identity: BaseIdentity = GlobalIdentities.resolve(
            value=self.identity,
            default=AWSIdentity.default(),
            platform=Platform.AWS,
        )
        object.__setattr__(self, "identity", _identity)
        return self

    @classmethod
    def from_setting(
        cls,
        setting: S3StoreSetting,
    ) -> S3Store:
        return cls(
            name=setting.name,
            bucket=setting.bucket,
            region=setting.region,
            prefix=setting.prefix,
            endpoint_url=setting.endpoint_url,
            identity=setting.identity,
            tags=setting.tags,
        )

    @property
    def uri(self) -> str:
        return f"s3://{self.bucket}/{self.prefix}"

    @property
    def client(self) -> S3Client:
        return S3Client.get_client(
            bucket=self.bucket,
            region=self.region,
            identity=self.identity,
            endpoint_url=self.endpoint_url,
        )

    def list_databases(self) -> list[S3StoreDatabase]:
        _databases: list[S3StoreDatabase] = []
        _folders = self.client.list_folders(
            prefix=f"{self.prefix}/",
            recursive=False,
        )
        for _folder in _folders:
            _prefix: str = _folder["prefix"]
            _databases.append(
                S3StoreDatabase(
                    name=PurePosixPath(_prefix.rstrip("/")).name,
                    bucket=self.bucket,
                    region=self.region,
                    prefix=_prefix,
                    endpoint_url=self.endpoint_url,
                    identity=self.identity,
                    _authorized=True,
                )
            )
        return _databases

    def database(
        self,
        name: str,
    ) -> S3StoreDatabase:
        return S3StoreDatabase(
            name=name,
            bucket=self.bucket,
            region=self.region,
            prefix=posixpath.join(self.prefix, name),
            endpoint_url=self.endpoint_url,
            identity=self.identity,
            _authorized=True,
        )

    def table(
        self,
        database: str,
        name: str,
        ttl_hours: float | None = None,
        max_items: int | None = None,
    ) -> S3StoreTable:
        return self.database(database).table(
            name=name,
            ttl_hours=ttl_hours,
            max_items=max_items,
        )
