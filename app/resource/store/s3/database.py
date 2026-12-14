from __future__ import annotations

import posixpath
from pathlib import PurePosixPath
from typing import ClassVar

from pydantic import Field, model_validator

from app.internal.constant.platform import Platform
from app.internal.constant.storesystem import StoreSystem
from app.internal.util.frn import IFrn
from app.internal.util.prefix import IPrefix
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws import AWSIdentity
from app.resource.store._common._database import BaseDatabase
from app.resource.store.s3.table import S3StoreTable
from app.setting._identity import AWSIdentitySetting


class S3StoreDatabase(BaseDatabase):
    """
    S3 store database backed by a single prefix under the parent store prefix.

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
            Database name, single path segment.
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        prefix (str):
            Database prefix, derived from the parent store prefix and name.
        endpoint_url (str | None):
            Custom endpoint for S3-compatible services, default AWS
        identity (AWSIdentity):
            AWS identity associated with the database.
        tags (dict[str, str]):
            Database tags

    Methods:
    ----------
        list_tables() -> list[S3StoreTable]:
            Enumerate the *.json tables that currently exist directly under this database.
        table(name: str, ttl_hours: float | None = None, max_items: int | None = None) -> S3StoreTable:
            Only entry point for building a table under this database.
        delete(name: str, strict: bool = False) -> None:
            Delete a table's JSON object by name; raises FileNotFoundError if missing and strict is True.

    """

    # Enforced public class variables
    storesystem: ClassVar[StoreSystem] = StoreSystem.S3
    platform: ClassVar[Platform] = Platform.AWS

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
    prefix: str = Field(
        ...,
        description="[NoOps] Database prefix, derived from the parent store prefix and name",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[NoOps] Custom endpoint for S3-compatible services, default AWS",
    )
    identity: AWSIdentity | AWSIdentitySetting | str | None = Field(
        ...,
        description="[NoOps] AWS identity associated with the database",
    )

    @model_validator(mode="after")
    def _derive_prefix(self) -> "S3StoreDatabase":
        _p = IPrefix.resolve(value=self.prefix)
        object.__setattr__(self, "prefix", _p)
        return self

    @model_validator(mode="after")
    def _derive_identity(self) -> "S3StoreDatabase":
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
                f"platform={self.platform}",
                f"storesystem={self.storesystem}",
                f"bucket={self.bucket}",
                f"prefix={self.prefix}",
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

    def list_tables(self) -> list[S3StoreTable]:
        _tables: list[S3StoreTable] = []
        _objects = self.client.list_objects(
            prefix=f"{self.prefix}/",
            pattern="*.json",
            recursive=False,
        )
        for _object in _objects:
            _tables.append(
                S3StoreTable(
                    name=PurePosixPath(_object["key"]).stem,
                    bucket=self.bucket,
                    region=self.region,
                    key=_object["key"],
                    endpoint_url=self.endpoint_url,
                    identity=self.identity,
                    _authorized=True,
                )
            )
        return _tables

    def table(
        self,
        name: str,
        ttl_hours: float | None = None,
        max_items: int | None = None,
    ) -> S3StoreTable:
        return S3StoreTable(
            name=name,
            bucket=self.bucket,
            region=self.region,
            key=posixpath.join(self.prefix, f"{name}.json"),
            endpoint_url=self.endpoint_url,
            identity=self.identity,
            ttl_hours=ttl_hours,
            max_items=max_items,
            _authorized=True,
        )

    def delete(
        self,
        name: str,
        strict: bool = False,
    ) -> None:
        _key: str = posixpath.join(self.prefix, f"{name}.json")
        # S3 deletes a missing key without error, probe first so strict can report it
        try:
            self.client.get_object(_key)
        except FileNotFoundError:
            if strict:
                raise FileNotFoundError(f"Table {name} does not exist at prefix {self.prefix}")
            return
        self.client.delete_object(_key)
