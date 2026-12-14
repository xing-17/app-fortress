from __future__ import annotations

import boto3
import pytest
from moto import mock_aws
from pydantic import ValidationError

from app.internal.constant.assetfilekind import AssetFileKind
from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.platform import Platform
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.asset.s3.assetfile import S3Assetfile
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.identity.local.identity import LocalIdentity

_BUCKET = "fortress-test-bucket"
_REGION = "us-east-1"


def _identity() -> AWSIdentity:
    return AWSIdentity(
        name="id",
        type=AWSIdentityType.AK,
        access_key_id="testing",
        secret_access_key="testing",
        region=_REGION,
    )


def _file(key: str = "prices/data.csv", **kwargs) -> S3Assetfile:
    _args = {"bucket": _BUCKET, "region": _REGION, "key": key, "identity": _identity(), "_authorized": True}
    _args.update(kwargs)
    return S3Assetfile(**_args)


@pytest.fixture(autouse=True)
def _reset_state():
    GlobalIdentities.reset()
    S3Client.reset()
    AWSIdentity._sessions.clear()
    yield
    GlobalIdentities.reset()
    S3Client.reset()
    AWSIdentity._sessions.clear()


@pytest.fixture
def bucket():
    with mock_aws():
        boto3.client(
            "s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing"
        ).create_bucket(Bucket=_BUCKET)
        yield


class TestS3AssetfileInit:
    def test_missing_key_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Assetfile(bucket=_BUCKET, region=_REGION, _authorized=True)

    def test_missing_authorized_raises_value_error(self):
        with pytest.raises(ValueError):
            S3Assetfile(bucket=_BUCKET, region=_REGION, key="a.csv")

    def test_filesystem_and_platform_are_fixed(self):
        _f = _file()
        assert _f.filesystem == AssetFilesystem.S3
        assert _f.platform == Platform.AWS

    def test_default_identity_is_aws_identity_default(self):
        _f = S3Assetfile(bucket=_BUCKET, region=_REGION, key="a.csv", _authorized=True)
        assert _f.identity.name == AWSIdentity.default().name

    @pytest.mark.parametrize("key", ["", "dir/"])
    def test_invalid_key_is_rejected(self, key):
        with pytest.raises(ValueError):
            _file(key=key)

    def test_leading_and_trailing_slashes_are_stripped(self):
        assert _file(key="/a/b.csv").key == "a/b.csv"

    def test_platform_mismatch_identity_raises_value_error(self):
        GlobalIdentities.identities = {"a_local_identity": LocalIdentity(name="a_local_identity")}
        with pytest.raises(ValueError):
            _file(identity="a_local_identity")


class TestS3AssetfileFilekind:
    def test_parquet_suffix_is_derived(self):
        assert _file("a/b.parquet").filekind == AssetFileKind.PARQUET

    def test_unknown_suffix_falls_back_to_object(self):
        assert _file("a/b.csv").filekind == AssetFileKind.OBJECT

    def test_tags_follow_derived_filekind(self):
        assert _file("a/b.parquet").tags["filekind"] == "parquet"


class TestS3AssetfileProperties:
    def test_uri(self):
        assert _file("a/b.csv").uri == f"s3://{_BUCKET}/a/b.csv"

    def test_frn(self):
        assert _file("a/b.csv").frn == f"assetfile:platform=aws:bucket={_BUCKET}:key=a/b.csv"

    def test_name_stem_extension(self):
        _f = _file("a/b.csv")
        assert _f.name == "b.csv"
        assert _f.stem == "b"
        assert _f.extension == "csv"


class TestS3AssetfileReadWrite:
    def test_round_trip(self, bucket):
        _f = _file()
        _f.write_bytes(b"col\n1\n")
        assert _f.read_bytes() == b"col\n1\n"

    def test_read_missing_raises_file_not_found(self, bucket):
        with pytest.raises(FileNotFoundError):
            _file().read_bytes()

    def test_write_overwrites(self, bucket):
        _f = _file()
        _f.write_bytes(b"old")
        _f.write_bytes(b"new")
        assert _f.read_bytes() == b"new"


class TestS3AssetfileLoad:
    def test_refreshes_size_modified_at_and_metadata(self, bucket):
        _f = _file(metadata={"custom": "kept"})
        _f.write_bytes(b"hello")
        _f.load()
        assert _f.size == 5
        assert isinstance(_f.modified_at, float)
        assert _f.metadata["size"] == 5
        assert _f.metadata["custom"] == "kept"
        assert '"' not in _f.metadata["etag"]

    def test_empty_object_updates_size_to_zero(self, bucket):
        _f = _file(size=99)
        _f.write_bytes(b"")
        _f.load()
        assert _f.size == 0

    def test_missing_object_raises_file_not_found(self, bucket):
        with pytest.raises(FileNotFoundError):
            _file().load()
