from __future__ import annotations

import boto3
import pytest
from moto import mock_aws
from pydantic import ValidationError

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.store.s3.database import S3StoreDatabase
from app.resource.store.s3.store import S3Store
from app.resource.store.s3.table import S3StoreTable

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
def store():
    with mock_aws():
        boto3.client(
            "s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing"
        ).create_bucket(Bucket=_BUCKET)
        yield S3Store(name="s", bucket=_BUCKET, region=_REGION, identity=_identity())


class TestS3StoreDatabaseGovernedConstruction:
    def test_direct_construction_without_authorized_raises_validation_error(self, store):
        with pytest.raises(ValidationError):
            S3StoreDatabase(
                name="db",
                bucket=store.bucket,
                region=store.region,
                prefix="store/db",
                identity=store.identity,
            )


class TestS3StoreDatabaseDerive:
    def test_prefix_built_from_store_prefix_and_name(self, store):
        assert store.database("newdb").prefix == "store/newdb"

    def test_inherits_store_identity(self, store):
        assert store.database("newdb").identity is store.identity


class TestS3StoreDatabaseFrn:
    def test_frn_includes_bucket_and_prefix(self, store):
        assert (
            store.database("db").frn == f"store:database:platform=aws:storesystem=s3:bucket={_BUCKET}:prefix=store/db"
        )

    def test_same_name_under_different_prefixes_has_different_frn(self):
        first = S3Store(name="a", bucket=_BUCKET, region=_REGION, prefix="a", identity=_identity()).database("db")
        second = S3Store(name="b", bucket=_BUCKET, region=_REGION, prefix="b", identity=_identity()).database("db")
        assert first.frn != second.frn


class TestS3StoreDatabaseClient:
    def test_client_is_resolved_from_database_fields(self, store):
        db = store.database("db")
        client = db.client
        assert isinstance(client, S3Client)
        assert client.bucket == _BUCKET
        assert client.region == _REGION
        assert client.identity is store.identity


class TestS3StoreDatabaseListTables:
    def test_no_objects_returns_empty_list(self, store):
        assert store.database("db").list_tables() == []

    def test_builds_table_for_each_json_object(self, store):
        db = store.database("db")
        db.table("tbl_a").write("k", 1)
        db.table("tbl_b").write("k", 1)
        assert [t.name for t in db.list_tables()] == ["tbl_a", "tbl_b"]

    def test_only_json_objects_directly_under_the_database_count(self, store):
        db = store.database("db")
        db.table("tbl").write("k", 1)
        db.client.write_bytes("store/db/readme.txt", b"x")
        db.client.write_bytes("store/db/nested/deep.json", b"{}")
        assert [t.name for t in db.list_tables()] == ["tbl"]

    def test_sibling_database_with_shared_prefix_is_not_listed(self, store):
        store.database("db").table("tbl").write("k", 1)
        store.database("db_old").table("old").write("k", 1)
        assert [t.name for t in store.database("db").list_tables()] == ["tbl"]

    def test_table_inherits_database_identity(self, store):
        db = store.database("db")
        db.table("tbl").write("k", 1)
        assert db.list_tables()[0].identity is db.identity


class TestS3StoreDatabaseTableMethod:
    def test_builds_table_with_json_extension_under_database_prefix(self, store):
        tbl = store.database("db").table("mytable")
        assert isinstance(tbl, S3StoreTable)
        assert tbl.key == "store/db/mytable.json"

    def test_table_inherits_database_settings(self):
        store = S3Store(
            name="s", bucket=_BUCKET, region=_REGION, endpoint_url="http://127.0.0.1:5000", identity=_identity()
        )
        tbl = store.database("db").table("mytable")
        assert tbl.identity is store.identity
        assert tbl.endpoint_url == "http://127.0.0.1:5000"

    def test_building_a_table_does_not_create_the_object(self, store):
        store.database("db").table("mytable")
        assert store.database("db").list_tables() == []

    @pytest.mark.parametrize("bad_name", ["", ".", "..", "a/b", "a\\b"])
    def test_rejects_invalid_names(self, store, bad_name):
        with pytest.raises(ValidationError):
            store.database("db").table(bad_name)


class TestS3StoreDatabaseDelete:
    def test_deletes_existing_table_object(self, store):
        db = store.database("db")
        db.table("mytable").write("k", 1)
        db.delete("mytable")
        assert db.list_tables() == []

    def test_delete_leaves_other_tables(self, store):
        db = store.database("db")
        db.table("a").write("k", 1)
        db.table("b").write("k", 1)
        db.delete("a")
        assert [t.name for t in db.list_tables()] == ["b"]

    def test_missing_table_non_strict_does_nothing(self, store):
        store.database("db").delete("missing")

    def test_missing_table_strict_raises_file_not_found_error(self, store):
        with pytest.raises(FileNotFoundError):
            store.database("db").delete("missing", strict=True)
