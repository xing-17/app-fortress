from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.resource._client.s3.client import S3Client
from app.resource.identity.aws.identity import AWSIdentity

_BUCKET = "fortress-test-bucket"
_REGION = "us-east-1"


def _make_identity(name: str = "my-identity") -> AWSIdentity:
    return AWSIdentity(
        name=name,
        type=AWSIdentityType.AK,
        access_key_id="testing",
        secret_access_key="testing",
        region=_REGION,
    )


def _client_error(code: str, operation: str = "GetObject") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "boom"}}, operation)


@pytest.fixture(autouse=True)
def _reset_state():
    # S3Client._cache and AWSIdentity._sessions are process-wide, isolate tests from each other
    S3Client.reset()
    AWSIdentity._sessions.clear()
    yield
    S3Client.reset()
    AWSIdentity._sessions.clear()


@pytest.fixture
def s3():
    with mock_aws():
        boto3.client(
            "s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing"
        ).create_bucket(Bucket=_BUCKET)
        yield S3Client(bucket=_BUCKET, region=_REGION, identity=_make_identity())


class TestS3ClientInit:
    def test_stores_bucket_region_identity(self):
        identity = _make_identity()
        client = S3Client(bucket="b", region="r", identity=identity)
        assert client.bucket == "b"
        assert client.region == "r"
        assert client.identity is identity

    def test_defaults(self):
        client = S3Client(bucket="b", region="r", identity=_make_identity())
        assert client.endpoint_url is None
        assert client.connect_timeout == 120.0

    def test_client_is_not_created_eagerly(self):
        assert S3Client(bucket="b", region="r", identity=_make_identity())._client is None


class TestS3ClientResolve:
    def test_default_endpoint_is_regional_aws_host(self):
        assert S3Client.resolve_endpoint(region="eu-west-1") == "s3.eu-west-1.amazonaws.com"

    @pytest.mark.parametrize(
        ("endpoint_url", "expected"),
        [
            ("http://127.0.0.1:5000", "127.0.0.1:5000"),
            ("https://minio.example.com", "minio.example.com"),
            ("minio.example.com:9000", "minio.example.com:9000"),
        ],
    )
    def test_custom_endpoint_yields_host_without_scheme(self, endpoint_url, expected):
        assert S3Client.resolve_endpoint(region="r", endpoint_url=endpoint_url) == expected

    def test_use_ssl(self):
        assert S3Client.resolve_use_ssl() is True
        assert S3Client.resolve_use_ssl("https://x.example.com") is True
        assert S3Client.resolve_use_ssl("http://127.0.0.1:5000") is False

    def test_url_style_is_vhost_for_plain_aws_bucket(self):
        assert S3Client.resolve_url_style("my-bucket") == "vhost"

    def test_url_style_is_path_for_dotted_bucket(self):
        assert S3Client.resolve_url_style("my.dotted.bucket") == "path"

    def test_url_style_is_path_for_custom_endpoint(self):
        assert S3Client.resolve_url_style("my-bucket", "http://127.0.0.1:5000") == "path"


class TestS3ClientGetClient:
    def test_same_arguments_return_same_instance(self):
        identity = _make_identity()
        first = S3Client.get_client(bucket="b", region="r", identity=identity)
        second = S3Client.get_client(bucket="b", region="r", identity=identity)
        assert first is second

    def test_equal_identities_share_one_instance(self):
        first = S3Client.get_client(bucket="b", region="r", identity=_make_identity())
        second = S3Client.get_client(bucket="b", region="r", identity=_make_identity())
        assert first is second

    @pytest.mark.parametrize(
        "other",
        [
            {"bucket": "other"},
            {"region": "other"},
            {"endpoint_url": "http://127.0.0.1:5000"},
            {"connect_timeout": 5.0},
        ],
    )
    def test_different_arguments_return_different_instances(self, other):
        _args = {"bucket": "b", "region": "r", "identity": _make_identity()}
        first = S3Client.get_client(**_args)
        second = S3Client.get_client(**{**_args, **other})
        assert first is not second

    def test_different_identity_returns_different_instance(self):
        first = S3Client.get_client(bucket="b", region="r", identity=_make_identity("a"))
        second = S3Client.get_client(bucket="b", region="r", identity=_make_identity("b"))
        assert first is not second

    def test_cache_evicts_least_recently_used(self, monkeypatch):
        monkeypatch.setattr(S3Client, "_cache_max_size", 2)
        identity = _make_identity()
        first = S3Client.get_client(bucket="a", region="r", identity=identity)
        S3Client.get_client(bucket="b", region="r", identity=identity)
        S3Client.get_client(bucket="c", region="r", identity=identity)
        assert S3Client.get_client(bucket="a", region="r", identity=identity) is not first

    def test_reset_clears_cache(self):
        identity = _make_identity()
        first = S3Client.get_client(bucket="b", region="r", identity=identity)
        S3Client.reset()
        assert S3Client.get_client(bucket="b", region="r", identity=identity) is not first


class TestS3ClientClientProperty:
    def test_builds_boto3_s3_client_once(self):
        with mock_aws():
            client = S3Client(bucket="b", region=_REGION, identity=_make_identity())
            first = client.client
            assert first.meta.service_model.service_name == "s3"
            assert first.meta.region_name == _REGION
            assert client.client is first

    def test_timeouts_are_applied(self):
        with mock_aws():
            client = S3Client(bucket="b", region=_REGION, identity=_make_identity(), connect_timeout=7.0)
            assert client.client.meta.config.connect_timeout == 7.0
            assert client.client.meta.config.read_timeout == 7.0

    def test_custom_endpoint_is_applied(self):
        client = S3Client(
            bucket="b",
            region=_REGION,
            identity=_make_identity(),
            endpoint_url="http://127.0.0.1:5000",
        )
        assert client.client.meta.endpoint_url == "http://127.0.0.1:5000"


class TestS3ClientWriteAndRead:
    def test_round_trip(self, s3):
        s3.write_bytes("a/b.csv", b"col\n1\n")
        assert s3.read_bytes("a/b.csv") == b"col\n1\n"

    def test_write_overwrites_existing_object(self, s3):
        s3.write_bytes("k", b"old")
        s3.write_bytes("k", b"new")
        assert s3.read_bytes("k") == b"new"

    def test_empty_payload_round_trip(self, s3):
        s3.write_bytes("k", b"")
        assert s3.read_bytes("k") == b""

    def test_read_missing_key_raises_file_not_found(self, s3):
        with pytest.raises(FileNotFoundError):
            s3.read_bytes("missing")

    def test_read_other_client_error_is_reraised(self):
        client = S3Client(bucket="b", region="r", identity=_make_identity())
        client._client = MagicMock(get_object=MagicMock(side_effect=_client_error("AccessDenied")))
        with pytest.raises(ClientError):
            client.read_bytes("k")


class TestS3ClientListObjects:
    def _seed(self, s3: S3Client) -> None:
        for _key in ["root.csv", "p/year=2025/a.csv", "p/year=2026/b.csv", "p/year=2026/c.parquet", "q/d.csv"]:
            s3.write_bytes(_key, b"x")

    def test_lists_all_objects_sorted_by_key(self, s3):
        self._seed(s3)
        _keys = [m["key"] for m in s3.list_objects()]
        assert _keys == sorted(_keys)
        assert len(_keys) == 5

    def test_prefix_restricts_results(self, s3):
        self._seed(s3)
        assert [m["key"] for m in s3.list_objects(prefix="p/year=2026/")] == [
            "p/year=2026/b.csv",
            "p/year=2026/c.parquet",
        ]

    def test_pattern_filters_by_glob(self, s3):
        self._seed(s3)
        assert [m["key"] for m in s3.list_objects(pattern="*.parquet")] == ["p/year=2026/c.parquet"]

    def test_non_recursive_lists_only_one_level(self, s3):
        self._seed(s3)
        assert [m["key"] for m in s3.list_objects(prefix="", recursive=False)] == ["root.csv"]

    def test_metadata_fields(self, s3):
        s3.write_bytes("k", b"hello")
        _meta = s3.list_objects()[0]
        assert _meta["bucket"] == _BUCKET
        assert _meta["key"] == "k"
        assert _meta["size"] == 5
        assert isinstance(_meta["last_modified"], float)
        assert '"' not in _meta["etag"]
        assert _meta["storage_class"] == "STANDARD"

    def test_since_and_until_filter_by_modified_time(self, s3):
        s3.write_bytes("k", b"x")
        _now = time.time()
        assert len(s3.list_objects(since=_now - 60, until=_now + 60)) == 1
        assert s3.list_objects(since=_now + 60) == []
        assert s3.list_objects(until=_now - 60) == []

    def test_since_and_until_accept_datetime(self, s3):
        s3.write_bytes("k", b"x")
        _now = datetime.now(timezone.utc)
        assert len(s3.list_objects(since=_now - timedelta(minutes=1), until=_now + timedelta(minutes=1))) == 1
        assert s3.list_objects(since=_now + timedelta(minutes=1)) == []

    def test_empty_bucket_returns_empty_list(self, s3):
        assert s3.list_objects() == []

    def test_follows_pagination(self, s3):
        for _i in range(1005):
            s3.client.put_object(Bucket=_BUCKET, Key=f"many/{_i:04d}.csv", Body=b"x")
        assert len(s3.list_objects(prefix="many/")) == 1005


class TestS3ClientListFolders:
    def _seed(self, s3: S3Client) -> None:
        for _key in ["root.csv", "p/year=2025/a.csv", "p/year=2026/b.csv", "q/d.csv"]:
            s3.write_bytes(_key, b"x")

    def test_non_recursive_lists_one_level(self, s3):
        self._seed(s3)
        assert [f["prefix"] for f in s3.list_folders(recursive=False)] == ["p/", "q/"]

    def test_recursive_descends_into_subfolders(self, s3):
        self._seed(s3)
        assert [f["prefix"] for f in s3.list_folders()] == ["p/", "p/year=2025/", "p/year=2026/", "q/"]

    def test_prefix_scopes_the_listing(self, s3):
        self._seed(s3)
        assert [f["prefix"] for f in s3.list_folders(prefix="p/", recursive=False)] == [
            "p/year=2025/",
            "p/year=2026/",
        ]

    def test_pattern_filters_prefixes(self, s3):
        self._seed(s3)
        assert [f["prefix"] for f in s3.list_folders(pattern="*2026/")] == ["p/year=2026/"]

    def test_entries_carry_bucket(self, s3):
        self._seed(s3)
        assert s3.list_folders(recursive=False)[0]["bucket"] == _BUCKET

    def test_no_folders_returns_empty_list(self, s3):
        s3.write_bytes("root.csv", b"x")
        assert s3.list_folders() == []


class TestS3ClientGetObject:
    def test_returns_metadata(self, s3):
        s3.write_bytes("k", b"hello")
        _meta = s3.get_object("k")
        assert _meta["bucket"] == _BUCKET
        assert _meta["key"] == "k"
        assert _meta["size"] == 5
        assert isinstance(_meta["last_modified"], float)
        assert '"' not in _meta["etag"]

    def test_missing_key_raises_file_not_found(self, s3):
        with pytest.raises(FileNotFoundError):
            s3.get_object("missing")

    def test_other_client_error_is_reraised(self):
        client = S3Client(bucket="b", region="r", identity=_make_identity())
        client._client = MagicMock(head_object=MagicMock(side_effect=_client_error("403", "HeadObject")))
        with pytest.raises(ClientError):
            client.get_object("k")


class TestS3ClientDeleteObject:
    def test_removes_the_object(self, s3):
        s3.write_bytes("k", b"x")
        s3.delete_object("k")
        with pytest.raises(FileNotFoundError):
            s3.read_bytes("k")

    def test_missing_key_is_not_an_error(self, s3):
        s3.delete_object("missing")
