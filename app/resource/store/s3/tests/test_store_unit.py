from __future__ import annotations

import boto3
import pytest
from moto import mock_aws
from pydantic import ValidationError

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.platform import Platform
from app.internal.constant.storesystem import StoreSystem
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.identity.local.identity import LocalIdentity
from app.resource.store.s3.database import S3StoreDatabase
from app.resource.store.s3.store import S3Store
from app.resource.store.s3.table import S3StoreTable
from app.setting._store import S3StoreSetting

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


def _make_store(**kwargs) -> S3Store:
    _args = {"name": "s", "bucket": _BUCKET, "region": _REGION, "identity": _identity()}
    _args.update(kwargs)
    return S3Store(**_args)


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


class TestS3StoreInit:
    def test_missing_bucket_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Store(name="s", region=_REGION)

    def test_missing_region_raises_validation_error(self):
        with pytest.raises(ValidationError):
            S3Store(name="s", bucket=_BUCKET)

    def test_storesystem_and_platform_are_fixed(self):
        store = _make_store()
        assert store.storesystem == StoreSystem.S3
        assert store.platform == Platform.AWS

    def test_default_identity_is_aws_identity_default(self):
        store = S3Store(name="s", bucket=_BUCKET, region=_REGION)
        assert store.identity.name == AWSIdentity.default().name

    def test_default_prefix_is_store(self):
        assert _make_store().prefix == "store"

    def test_tags_include_name_storesystem_platform(self):
        store = _make_store()
        assert store.tags["name"] == "s"
        assert store.tags["storesystem"] == StoreSystem.S3
        assert store.tags["platform"] == Platform.AWS


class TestS3StoreDerive:
    def test_trailing_slashes_are_stripped(self):
        assert _make_store(prefix="my/prefix/").prefix == "my/prefix"

    def test_none_prefix_uses_default(self):
        assert _make_store(prefix=None).prefix == "store"

    def test_resolves_named_identity(self):
        _identity_obj = AWSIdentity(name="registered_aws_identity")
        GlobalIdentities.identities = {"registered_aws_identity": _identity_obj}
        assert _make_store(identity="registered_aws_identity").identity is _identity_obj

    def test_platform_mismatch_raises_value_error(self):
        GlobalIdentities.identities = {"a_local_identity": LocalIdentity(name="a_local_identity")}
        with pytest.raises(ValueError):
            _make_store(identity="a_local_identity")


class TestS3StoreUri:
    def test_uri(self):
        assert _make_store(prefix="my/prefix").uri == f"s3://{_BUCKET}/my/prefix"


class TestS3StoreClient:
    def test_client_is_resolved_from_store_fields(self):
        store = _make_store(endpoint_url="http://127.0.0.1:5000")
        client = store.client
        assert isinstance(client, S3Client)
        assert client.bucket == _BUCKET
        assert client.region == _REGION
        assert client.endpoint_url == "http://127.0.0.1:5000"
        assert client.identity is store.identity


class TestS3StoreFromSetting:
    def test_builds_store_from_setting_fields(self):
        _setting = S3StoreSetting(
            name="s",
            bucket=_BUCKET,
            region=_REGION,
            prefix="p",
            endpoint_url="http://127.0.0.1:5000",
            tags={"env": "prod"},
        )
        store = S3Store.from_setting(_setting)
        assert store.name == "s"
        assert store.bucket == _BUCKET
        assert store.region == _REGION
        assert store.prefix == "p"
        assert store.endpoint_url == "http://127.0.0.1:5000"
        assert store.tags["env"] == "prod"


class TestS3StoreListDatabases:
    def test_construction_does_not_touch_s3(self, monkeypatch):
        def _boom(**kwargs):
            raise AssertionError("construction must not build an S3 client")

        monkeypatch.setattr(S3Client, "get_client", _boom)
        _make_store()

    def test_empty_store_has_no_databases(self, bucket):
        assert _make_store().list_databases() == []

    def test_databases_are_discovered_from_prefixes(self, bucket):
        store = _make_store()
        store.table("db_a", "t").write("k", 1)
        store.table("db_b", "t").write("k", 1)
        assert [d.name for d in store.list_databases()] == ["db_a", "db_b"]

    def test_other_prefixes_are_not_databases(self, bucket):
        store = _make_store()
        store.table("db_a", "t").write("k", 1)
        store.client.write_bytes("elsewhere/x.json", b"{}")
        assert [d.name for d in store.list_databases()] == ["db_a"]

    def test_database_inherits_store_settings(self, bucket):
        store = _make_store()
        store.table("db_a", "t").write("k", 1)
        _db = store.list_databases()[0]
        assert _db.identity is store.identity
        assert _db.bucket == store.bucket
        assert _db.region == store.region
        assert _db.prefix == "store/db_a"


class TestS3StoreDatabaseMethod:
    def test_creates_database_under_store_prefix(self):
        db = _make_store(prefix="store").database("newdb")
        assert isinstance(db, S3StoreDatabase)
        assert db.prefix == "store/newdb"

    def test_database_inherits_store_settings(self):
        store = _make_store(endpoint_url="http://127.0.0.1:5000")
        db = store.database("newdb")
        assert db.identity is store.identity
        assert db.endpoint_url == "http://127.0.0.1:5000"

    @pytest.mark.parametrize("bad_name", ["", ".", "..", "a/b", "a\\b"])
    def test_rejects_invalid_names(self, bad_name):
        with pytest.raises(ValidationError):
            _make_store().database(bad_name)


class TestS3StoreTableMethod:
    def test_table_is_built_through_database(self):
        tbl = _make_store().table("db", "tbl", ttl_hours=1, max_items=3)
        assert isinstance(tbl, S3StoreTable)
        assert tbl.key == "store/db/tbl.json"
        assert tbl.ttl_hours == 1
        assert tbl.max_items == 3


@pytest.mark.parametrize("klass", [S3Store, S3StoreDatabase, S3StoreTable])
def test_storesystem_and_platform_are_class_vars(klass):
    assert "storesystem" not in klass.model_fields
    assert "platform" not in klass.model_fields
    assert klass.storesystem == StoreSystem.S3
    assert klass.platform == Platform.AWS
