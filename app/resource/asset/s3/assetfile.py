from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any, ClassVar

from pydantic import Field, model_validator

from app.internal.constant.assetfilekind import AssetFileKind
from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.platform import Platform
from app.internal.util.frn import IFrn
from app.internal.util.prefix import IPrefix
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.asset._common._assetfile import BaseAssetfile
from app.resource.identity.aws import AWSIdentity


class S3Assetfile(BaseAssetfile):
    """
    S3 assetfile, a single object at a key of an S3 bucket.

    Attributes:
    ----------
        uri (str):
            URI of the S3 assetfile
        frn (str):
            FRN of the S3 assetfile
        stem (str):
            File name without extension
        extension (str):
            File extension
        name (str):
            File name with extension
        client (S3Client):
            S3 client lazily resolved and cached by bucket/region/identity/endpoint_url

    Args:
    ----------
        bucket (str):
            S3 bucket name
        region (str):
            S3 bucket region
        key (str):
            Non-empty S3 object key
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
            Derived from the key suffix unless given
        partitions (dict[str, str]):
            Parsed by the owning S3Asset from the "key=value" segments under the asset prefix, not derived from the key
        size (int | None):
            File size in bytes
        modified_at (float | None):
            Last modified timestamp
        metadata (dict[str, Any]):
            Raw S3 object metadata
        tags (dict[str, str]):
            S3 assetfile tags

    Methods:
    ----------
        read_bytes() -> bytes:
            Read the assetfile from S3; raises FileNotFoundError when the key does not exist.
        write_bytes(data: bytes) -> None:
            Write bytes to the S3 key of the assetfile.
        load() -> None:
            Refresh size/modified_at/metadata from the HEAD metadata of the S3 object.

    Example:
    ----------
        >>> assetfile = asset.assetfile("data.csv", partitions={"year": "2026", "month": "01"})
        >>> assetfile.write_bytes(b"col1,col2\\n1,2\\n")
        >>> assetfile.partitions
        {'year': '2026', 'month': '01'}

    """

    # Enforced public class variables
    filesystem: ClassVar[AssetFilesystem] = AssetFilesystem.S3
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    # [Inherited] filekind: AssetFileKind
    # [Inherited] partitions: dict[str, str]
    # [Inherited] size: int | None
    # [Inherited] modified_at: float | None
    # [Inherited] metadata: dict[str, Any]
    # [Inherited] tags: dict[str, Any]
    bucket: str = Field(
        ...,
        description="[Required] S3 bucket name",
    )
    region: str = Field(
        ...,
        description="[Required] S3 bucket region",
    )
    key: str = Field(
        ...,
        description="[Required] Non-empty S3 object key",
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
    def _derive_key(self) -> "S3Assetfile":
        IPrefix.validate_key(self.key)
        _key: str = IPrefix.resolve(self.key)
        object.__setattr__(self, "key", _key)
        return self

    @model_validator(mode="after")
    def _derive_identity(self) -> "S3Assetfile":
        _identity: AWSIdentity = GlobalIdentities.resolve(
            value=self.identity,
            platform=Platform.AWS,
            default=AWSIdentity.default(),
        )
        object.__setattr__(self, "identity", _identity)
        return self

    @model_validator(mode="after")
    def _derive_filekind(self) -> "S3Assetfile":
        _val: str = PurePosixPath(self.key).suffix.lstrip(".").strip().lower()
        for _member in AssetFileKind:
            if _member.value == _val:
                object.__setattr__(self, "filekind", _member)
                break
        else:
            object.__setattr__(self, "filekind", AssetFileKind.OBJECT)
        # tags were snapshotted before filekind was derived; resync now.
        self._update_tags()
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
        return f"s3://{self.bucket}/{self.key}"

    @property
    def stem(self) -> str:
        return PurePosixPath(self.key).stem

    @property
    def extension(self) -> str:
        return PurePosixPath(self.key).suffix.lstrip(".")

    @property
    def frn(self) -> str:
        return IFrn.resolve(
            [
                "assetfile",
                f"platform={self.platform}",
                f"bucket={self.bucket}",
                f"key={self.key}",
            ]
        )

    @property
    def name(self) -> str:
        return PurePosixPath(self.key).name

    def read_bytes(self) -> bytes:
        return self.client.read_bytes(self.key)

    def write_bytes(
        self,
        data: bytes,
    ) -> None:
        self.client.write_bytes(
            key=self.key,
            data=data,
        )

    def load(self) -> None:
        _meta: dict[str, Any] = self.client.get_object(self.key)
        _origin: dict[str, Any] = dict(self.metadata)
        _origin.update(
            {
                "etag": _meta.get("etag"),
                "last_modified": _meta.get("last_modified"),
                "size": _meta.get("size"),
                "storage_class": _meta.get("storage_class"),
            }
        )
        object.__setattr__(self, "metadata", _origin)
        _last_modified: float | None = _meta.get("last_modified")
        if _last_modified:
            object.__setattr__(self, "modified_at", _last_modified)
        _size: int | None = _meta.get("size")
        if _size is not None:
            object.__setattr__(self, "size", _size)
