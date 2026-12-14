from __future__ import annotations

import posixpath
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any, ClassVar

from pydantic import Field, model_validator

from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.platform import Platform
from app.internal.util.frn import IFrn
from app.internal.util.partition import IPartition
from app.internal.util.prefix import IPrefix
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.asset._common._asset import BaseAsset
from app.resource.asset._common._mount import DRAMount
from app.resource.asset.s3.assetfile import S3Assetfile
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.identity.aws.identitysecret import AWSIdentitySecret


class S3Asset(BaseAsset):
    """
    S3 asset, a collection of S3 assetfiles, optionally laid out by partition prefixes.

    Attributes:
    ----------
        uri (str):
            URI of the S3 asset
        frn (str):
            FRN of the S3 asset
        name (str):
            S3 asset name (last segment of the prefix)
        object_pattern (str):
            Glob pattern matching files by filekind
        partition_pattern (str):
            Glob pattern matching the partition sub-directories
        full_pattern (str):
            Full glob pattern matching the assetfiles of this asset
        client (S3Client):
            S3 client lazily resolved and cached by bucket/region/identity/endpoint_url

    Args:
    ----------
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        prefix (str):
            S3 key prefix, default empty string
        endpoint_url (str | None):
            Custom endpoint for S3-compatible services, default AWS
        connect_timeout (float):
            Connect and read timeout in seconds, default 120
        identity (AWSIdentity | str | None):
            AWS identity
        filesystem (Literal[AssetFilesystem.S3]):
            Fixed as AssetFilesystem.S3
        platform (Literal[Platform.AWS]):
            Fixed as Platform.AWS
        filekind (AssetFileKind):
            Asset file kind, default AssetFileKind.OBJECT
        partitions (list[str]):
            Partition keys declared by the asset (e.g. ["year", "month"])
        tags (dict[str, str]):
            S3 asset tags

    Methods:
    ----------
        get_dra_mount() -> DRAMount:
            Get the DRA mount settings for this asset
        list_assetfiles(since=None, until=None, recursive=True) -> list[S3Assetfile]:
            List assetfiles under bucket/prefix matching full_pattern, optionally filtered by modified time.
        list_objects(pattern=None, since=None, until=None, recursive=True) -> list[S3Assetfile]:
            List assetfiles under bucket/prefix matching any pattern.
        assetfile(name, partitions=None) -> S3Assetfile:
            Construct an S3Assetfile under this asset, rejected when partition keys differ from the declaration.

    Example:
    ----------
        >>> vault = S3Vault.from_setting(S3VaultSetting(name="my_vault", bucket="my-bucket", region="us-east-1"))
        >>> asset = vault.asset("prices", partitions=["year", "month"])
        >>> assetfile = asset.assetfile("data.csv", partitions={"year": "2026", "month": "01"})

    """

    # Enforced public class variables
    filesystem: ClassVar[AssetFilesystem] = AssetFilesystem.S3
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    # [Inherited] filekind: AssetFileKind
    # [Inherited] partitions: list[str]
    # [Inherited] tags: dict[str, str]
    bucket: str = Field(
        ...,
        description="[Required] S3 bucket name",
    )
    region: str = Field(
        ...,
        description="[Required] S3 bucket region",
    )
    prefix: str = Field(
        default="",
        description="[Optional] S3 key prefix",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[Optional] Custom endpoint for S3-compatible services, default AWS",
    )
    connect_timeout: float = Field(
        default=120.0,
        gt=0,
        description="[Optional] Connect and read timeout in seconds",
    )
    identity: AWSIdentity | str | None = Field(
        default_factory=AWSIdentity.default,
        description="[Optional] AWS identity",
    )

    @model_validator(mode="after")
    def _derive_prefix(self) -> "S3Asset":
        _p = IPrefix.resolve(self.prefix)
        object.__setattr__(self, "prefix", _p)
        return self

    @model_validator(mode="after")
    def _derive_identity(self) -> "S3Asset":
        _identity: AWSIdentity = GlobalIdentities.resolve(
            value=self.identity,
            platform=Platform.AWS,
            default=AWSIdentity.default(),
        )
        object.__setattr__(self, "identity", _identity)
        return self

    @property
    def client(self) -> S3Client:
        return S3Client.get_client(
            bucket=self.bucket,
            region=self.region,
            identity=self.identity,
            endpoint_url=self.endpoint_url,
            connect_timeout=self.connect_timeout,
        )

    @property
    def uri(self) -> str:
        return f"s3://{self.bucket}/{self.prefix}"

    @property
    def frn(self) -> str:
        return IFrn.resolve(
            [
                "asset",
                f"platform={self.platform}",
                f"bucket={self.bucket}",
                f"prefix={self.prefix}",
            ]
        )

    @property
    def name(self) -> str:
        return PurePosixPath(self.prefix).name

    # @property: object_pattern from BaseAsset

    # @property: partition_pattern from BaseAsset

    @property
    def full_pattern(self) -> str:
        _obj_expr: str = self.object_pattern
        _base_expr: str = f"{self.prefix}"
        if not self.partitions:
            return f"*{_base_expr}/{_obj_expr}"
        else:
            return f"*{_base_expr}/{self.partition_pattern}/{_obj_expr}"

    def get_dra_mount(self) -> DRAMount:
        if self.prefix:
            _root: str = f"s3://{self.bucket}/{self.prefix}"
        else:
            _root: str = f"s3://{self.bucket}"

        _secret: AWSIdentitySecret = self.identity.as_secret()
        return DRAMount(
            scheme="s3",
            pattern=self._mount_glob(_root),
            scope=f"{_root}/",
            partitions=self.partitions,
            endpoint=S3Client.resolve_endpoint(
                region=self.region,
                endpoint_url=self.endpoint_url,
            ),
            region=self.region,
            url_style=S3Client.resolve_url_style(
                bucket=self.bucket,
                endpoint_url=self.endpoint_url,
            ),
            use_ssl=S3Client.resolve_use_ssl(self.endpoint_url),
            key_id=_secret.access_key_id,
            secret=_secret.secret_access_key,
            session_token=_secret.session_token,
        )

    def list_assetfiles(
        self,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
        recursive: bool = True,
    ) -> list["S3Assetfile"]:
        return self.list_objects(
            pattern=self.full_pattern,
            since=since,
            until=until,
            recursive=recursive,
        )

    def list_objects(
        self,
        pattern: str | None = None,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
        recursive: bool = True,
    ) -> list["S3Assetfile"]:
        _files: list["S3Assetfile"] = []
        # trailing "/" keeps "prices" from matching the keys of "prices_old"
        _list_prefix: str = f"{self.prefix}/" if self.prefix else ""
        _targets: list[dict[str, Any]] = self.client.list_objects(
            prefix=_list_prefix,
            pattern=pattern,
            since=since,
            until=until,
            recursive=recursive,
        )
        for _meta in _targets:
            _last_modified: float | None = _meta.get("last_modified")
            _size: int | None = _meta.get("size")
            _o_meta: dict[str, Any] = {
                "etag": _meta.get("etag"),
                "last_modified": _last_modified,
                "size": _size,
                "storage_class": _meta.get("storage_class"),
            }
            _o_meta = {k: v for k, v in _o_meta.items() if v is not None}
            # relative segments under the asset prefix
            _rel_segments: list[str] = _meta["key"][len(_list_prefix) :].split("/")[:-1]
            _files.append(
                S3Assetfile(
                    bucket=self.bucket,
                    region=self.region,
                    key=_meta["key"],
                    identity=self.identity,
                    partitions=IPartition.resolve(_rel_segments),
                    metadata=_o_meta,
                    modified_at=_last_modified,
                    size=_size,
                    tags=self.tags,
                    endpoint_url=self.endpoint_url,
                    connect_timeout=self.connect_timeout,
                    _authorized=True,
                )
            )
        return _files

    def assetfile(
        self,
        name: str,
        partitions: dict[str, str] | None = None,
    ) -> "S3Assetfile":
        _partitions: dict[str, str] = partitions or {}

        # Ensure partitions are consistent
        _ptn_keys: set[str] = set(_partitions.keys())
        if _ptn_keys != set(self.partitions):
            raise ValueError(f"Partitions must be {self.partitions}, got {list(_ptn_keys)}")

        _ordered: dict[str, str] = {k: _partitions[k] for k in self.partitions}
        _rel: str = IPartition.to_string(_ordered)
        _segments: list[str] = [self.prefix, *([_rel] if _rel else []), name]
        _full_key: str = posixpath.join(*_segments)

        _assetfile: S3Assetfile = S3Assetfile(
            bucket=self.bucket,
            region=self.region,
            key=_full_key,
            identity=self.identity,
            partitions=_ordered,
            tags=self.tags,
            endpoint_url=self.endpoint_url,
            connect_timeout=self.connect_timeout,
            _authorized=True,
        )
        if _assetfile.filekind != self.filekind:
            raise ValueError(f"Assetfile must be {self.filekind}, got {_assetfile.filekind}")
        return _assetfile
