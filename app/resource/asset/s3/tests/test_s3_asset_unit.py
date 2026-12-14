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
from app.resource.asset._common._mount import DRAMount
from app.resource.asset.s3.asset import S3Asset
from app.resource.asset.s3.assetfile import S3Assetfile
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.identity.aws.identitysecret import AWSIdentitySecret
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


def _asset(**kwargs) -> S3Asset:
    _args = {"bucket": _BUCKET, "region": _REGION, "identity": _identity(), "_authorized": True}
    _args.update(kwargs)
    return S3Asset(**_args)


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


class TestS3AssetInit:
    def test_missing_bucket_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Asset(region=_REGION, _authorized=True)

    def test_missing_region_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Asset(bucket=_BUCKET, _authorized=True)

    def test_missing_authorized_raises_value_error(self):
        with pytest.raises(ValueError):
            S3Asset(bucket=_BUCKET, region=_REGION)

    def test_filesystem_and_platform_are_fixed(self):
        asset = S3Asset(bucket=_BUCKET, region=_REGION, _authorized=True)
        assert asset.filesystem == AssetFilesystem.S3
        assert asset.platform == Platform.AWS

    def test_defaults(self):
        asset = S3Asset(bucket=_BUCKET, region=_REGION, _authorized=True)
        assert asset.identity.name == AWSIdentity.default().name
        assert asset.filekind == AssetFileKind.OBJECT
        assert asset.partitions == []
        assert asset.prefix == ""
        assert asset.endpoint_url is None


class TestS3AssetDerive:
    def test_trailing_slashes_are_stripped(self):
        assert _asset(prefix="a/b/").prefix == "a/b"

    def test_resolves_named_identity(self):
        identity = AWSIdentity(name="registered_aws_identity")
        GlobalIdentities.identities = {"registered_aws_identity": identity}
        assert _asset(identity="registered_aws_identity").identity is identity

    def test_platform_mismatch_raises_value_error(self):
        GlobalIdentities.identities = {"a_local_identity": LocalIdentity(name="a_local_identity")}
        with pytest.raises(ValueError):
            _asset(identity="a_local_identity")


class TestS3AssetUriFrnAndName:
    def test_uri(self):
        assert _asset(prefix="prices").uri == f"s3://{_BUCKET}/prices"

    def test_frn(self):
        assert _asset(prefix="prices").frn == f"asset:platform=aws:bucket={_BUCKET}:prefix=prices"

    def test_name_is_last_prefix_segment(self):
        assert _asset(prefix="a/b/prices").name == "prices"


class TestS3AssetFullPattern:
    def test_without_partitions(self):
        assert _asset(prefix="prices").full_pattern == "*prices/*"

    def test_with_partitions(self):
        assert _asset(prefix="prices", partitions=["year", "month"]).full_pattern == "*prices/year=*/month=*/*"

    def test_with_filekind(self):
        assert _asset(prefix="prices", filekind=AssetFileKind.PARQUET).full_pattern == "*prices/*.parquet"


class TestS3AssetGetDraMount:
    @pytest.fixture(autouse=True)
    def _fake_secret(self, monkeypatch):
        monkeypatch.setattr(
            AWSIdentity,
            "as_secret",
            lambda self: AWSIdentitySecret(
                access_key_id="AKID",
                secret_access_key="topsecret",
                session_token="sts-token",
            ),
        )

    def test_is_an_s3_mount_with_vhost_style_on_aws(self):
        mount = _asset(prefix="prices").get_dra_mount()
        assert isinstance(mount, DRAMount)
        assert mount.scheme == "s3"
        assert mount.url_style == "vhost"
        assert mount.region == _REGION
        assert mount.use_ssl is True

    def test_scope_and_pattern(self):
        mount = _asset(prefix="prices").get_dra_mount()
        assert mount.scope == f"s3://{_BUCKET}/prices/"
        assert mount.pattern == f"s3://{_BUCKET}/prices/*"

    def test_empty_prefix_scopes_the_whole_bucket(self):
        mount = _asset().get_dra_mount()
        assert mount.scope == f"s3://{_BUCKET}/"
        assert mount.pattern == f"s3://{_BUCKET}/*"

    def test_partitions_and_filekind_shape_the_pattern(self):
        mount = _asset(prefix="prices", partitions=["year", "month"], filekind=AssetFileKind.PARQUET).get_dra_mount()
        assert mount.pattern == f"s3://{_BUCKET}/prices/year=*/month=*/*.parquet"
        assert mount.partitions == ["year", "month"]

    def test_regional_aws_endpoint(self):
        assert _asset(region="eu-west-1").get_dra_mount().endpoint == "s3.eu-west-1.amazonaws.com"

    def test_custom_http_endpoint_uses_path_style_without_ssl(self):
        mount = _asset(endpoint_url="http://127.0.0.1:5000").get_dra_mount()
        assert mount.endpoint == "127.0.0.1:5000"
        assert mount.url_style == "path"
        assert mount.use_ssl is False

    def test_dotted_bucket_uses_path_style(self):
        assert _asset(bucket="my.dotted.bucket").get_dra_mount().url_style == "path"

    def test_credentials_come_from_identity_secret(self):
        mount = _asset().get_dra_mount()
        assert mount.key_id == "AKID"
        assert mount.secret.get_secret_value() == "topsecret"
        assert mount.session_token.get_secret_value() == "sts-token"

    def test_long_lived_key_has_no_session_token(self, monkeypatch):
        monkeypatch.setattr(
            AWSIdentity,
            "as_secret",
            lambda self: AWSIdentitySecret(access_key_id="AKID", secret_access_key="topsecret"),
        )
        assert _asset().get_dra_mount().session_token is None

    def test_secret_is_fetched_on_every_call(self, monkeypatch):
        _calls = []

        def _as_secret(self):
            _calls.append(1)
            return AWSIdentitySecret(access_key_id=f"AKID{len(_calls)}", secret_access_key="s")

        monkeypatch.setattr(AWSIdentity, "as_secret", _as_secret)
        asset = _asset()
        assert asset.get_dra_mount().key_id == "AKID1"
        assert asset.get_dra_mount().key_id == "AKID2"

    def test_mount_does_not_expose_secret_in_describe(self):
        _described = _asset().get_dra_mount().describe()
        assert "topsecret" not in _described
        assert "sts-token" not in _described

    def test_does_not_create_an_s3_client(self, monkeypatch):
        def _boom(**kwargs):
            raise AssertionError("get_dra_mount must not build an S3 client")

        monkeypatch.setattr(S3Client, "get_client", _boom)
        _asset().get_dra_mount()


class TestS3AssetClient:
    def test_client_is_resolved_from_asset_fields(self):
        asset = _asset(endpoint_url="http://127.0.0.1:5000", connect_timeout=9.0)
        client = asset.client
        assert isinstance(client, S3Client)
        assert client.bucket == _BUCKET
        assert client.region == _REGION
        assert client.endpoint_url == "http://127.0.0.1:5000"
        assert client.connect_timeout == 9.0
        assert asset.client is client


class TestS3AssetListObjects:
    def _seed(self, keys: list[str]) -> None:
        _client = boto3.client("s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing")
        for _key in keys:
            _client.put_object(Bucket=_BUCKET, Key=_key, Body=b"x")

    def test_empty_bucket_returns_empty_list(self, bucket):
        assert _asset(prefix="prices").list_objects() == []

    def test_builds_assetfile_for_each_object(self, bucket):
        self._seed(["prices/a.csv", "prices/b.csv"])
        _files = _asset(prefix="prices").list_objects()
        assert [f.key for f in _files] == ["prices/a.csv", "prices/b.csv"]
        assert all(isinstance(f, S3Assetfile) for f in _files)

    def test_prefix_does_not_match_sibling_prefix(self, bucket):
        self._seed(["prices/a.csv", "prices_old/a.csv"])
        assert [f.key for f in _asset(prefix="prices").list_objects()] == ["prices/a.csv"]

    def test_assetfile_inherits_asset_settings(self, bucket):
        self._seed(["prices/a.csv"])
        identity = _identity()
        asset = _asset(prefix="prices", identity=identity, endpoint_url=None, connect_timeout=9.0, tags={"env": "t"})
        _file = asset.list_objects()[0]
        assert _file.identity is identity
        assert _file.connect_timeout == 9.0
        assert _file.tags["env"] == "t"

    def test_size_modified_at_and_metadata_come_from_listing(self, bucket):
        self._seed(["prices/a.csv"])
        _file = _asset(prefix="prices").list_objects()[0]
        assert _file.size == 1
        assert isinstance(_file.modified_at, float)
        assert _file.metadata["size"] == 1
        assert _file.metadata["storage_class"] == "STANDARD"
        assert "etag" in _file.metadata

    def test_partitions_are_derived_relative_to_asset_prefix(self, bucket):
        self._seed(["prices/year=2026/month=01/a.csv"])
        _file = _asset(prefix="prices", partitions=["year", "month"]).list_objects()[0]
        assert _file.partitions == {"year": "2026", "month": "01"}

    def test_partition_like_segments_above_prefix_are_ignored(self, bucket):
        self._seed(["env=prod/prices/a.csv"])
        assert _asset(prefix="env=prod/prices").list_objects()[0].partitions == {}

    def test_empty_prefix_lists_from_bucket_root(self, bucket):
        self._seed(["root.csv", "dir/x.csv"])
        assert [f.key for f in _asset().list_objects()] == ["dir/x.csv", "root.csv"]

    def test_pattern_filters_objects(self, bucket):
        self._seed(["prices/a.csv", "prices/b.parquet"])
        assert [f.key for f in _asset(prefix="prices").list_objects(pattern="*.parquet")] == ["prices/b.parquet"]

    def test_non_recursive_skips_nested_objects(self, bucket):
        self._seed(["prices/a.csv", "prices/year=2026/b.csv"])
        assert [f.key for f in _asset(prefix="prices").list_objects(recursive=False)] == ["prices/a.csv"]


class TestS3AssetListAssetfiles:
    def _seed(self, keys: list[str]) -> None:
        _client = boto3.client("s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing")
        for _key in keys:
            _client.put_object(Bucket=_BUCKET, Key=_key, Body=b"x")

    def test_uses_full_pattern(self, bucket):
        self._seed(["prices/year=2026/a.parquet", "prices/year=2026/readme.txt", "prices/other.parquet"])
        asset = _asset(prefix="prices", partitions=["year"], filekind=AssetFileKind.PARQUET)
        assert [f.key for f in asset.list_assetfiles()] == ["prices/year=2026/a.parquet"]


class TestS3AssetAssetfile:
    def test_without_partitions(self):
        _file = _asset(prefix="prices").assetfile("data.csv")
        assert isinstance(_file, S3Assetfile)
        assert _file.key == "prices/data.csv"
        assert _file.partitions == {}

    def test_with_partitions_in_declared_order(self):
        _file = _asset(prefix="prices", partitions=["year", "month"]).assetfile(
            "data.csv", partitions={"month": "01", "year": "2026"}
        )
        assert _file.key == "prices/year=2026/month=01/data.csv"
        assert list(_file.partitions) == ["year", "month"]

    def test_mismatched_partition_keys_raise_value_error(self):
        with pytest.raises(ValueError):
            _asset(prefix="prices", partitions=["year"]).assetfile("data.csv", partitions={"month": "01"})

    def test_missing_required_partitions_raise_value_error(self):
        with pytest.raises(ValueError):
            _asset(prefix="prices", partitions=["year"]).assetfile("data.csv")

    def test_inherits_asset_settings(self):
        identity = _identity()
        asset = _asset(prefix="prices", identity=identity, endpoint_url="http://127.0.0.1:5000", tags={"env": "t"})
        _file = asset.assetfile("data.csv")
        assert _file.identity is identity
        assert _file.endpoint_url == "http://127.0.0.1:5000"
        assert _file.tags["env"] == "t"

    def test_filekind_mismatch_raises_value_error(self):
        with pytest.raises(ValueError):
            _asset(prefix="prices", filekind=AssetFileKind.PARQUET).assetfile("data.csv")

    def test_filekind_match_succeeds(self):
        _file = _asset(prefix="prices", filekind=AssetFileKind.PARQUET).assetfile("data.parquet")
        assert _file.filekind == AssetFileKind.PARQUET
