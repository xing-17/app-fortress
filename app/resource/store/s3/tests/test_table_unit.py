from __future__ import annotations

import json
from unittest.mock import MagicMock

import boto3
import pytest
from moto import mock_aws
from pydantic import ValidationError

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.util.clock import IClock
from app.resource._client.s3.client import S3Client
from app.resource._global.identities import GlobalIdentities
from app.resource.identity.aws.identity import AWSIdentity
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
    S3StoreTable._locks.clear()
    yield
    GlobalIdentities.reset()
    S3Client.reset()
    AWSIdentity._sessions.clear()
    S3StoreTable._locks.clear()


@pytest.fixture
def store():
    with mock_aws():
        boto3.client(
            "s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing"
        ).create_bucket(Bucket=_BUCKET)
        yield S3Store(name="s", bucket=_BUCKET, region=_REGION, identity=_identity())


@pytest.fixture
def tbl(store) -> S3StoreTable:
    return store.database("db").table("tbl")


class TestS3StoreTableGovernedConstruction:
    def test_direct_construction_without_authorized_raises_validation_error(self, tbl):
        with pytest.raises(ValidationError):
            S3StoreTable(
                name="tbl2", bucket=tbl.bucket, region=tbl.region, key="store/db/tbl2.json", identity=tbl.identity
            )


class TestS3StoreTableDeriveKey:
    @pytest.mark.parametrize("key", ["store/db/tbl/", ""])
    def test_invalid_key_raises_validation_error(self, key):
        with pytest.raises(ValidationError):
            S3StoreTable(
                name="tbl",
                bucket=_BUCKET,
                region=_REGION,
                key=key,
                identity=_identity(),
                _authorized=True,
            )


class TestS3StoreTableFrn:
    def test_frn_includes_bucket_and_key(self, tbl):
        assert tbl.frn == f"store:database:table:platform=aws:storesystem=s3:bucket={_BUCKET}:key=store/db/tbl.json"

    def test_same_name_under_different_databases_has_different_frn(self, store):
        assert store.table("db_a", "tbl").frn != store.table("db_b", "tbl").frn


class TestS3StoreTableWriteRead:
    def test_write_then_read_returns_same_value(self, tbl):
        tbl.write("k1", {"a": 1})
        assert tbl.read("k1") == {"a": 1}

    def test_object_lands_at_table_key(self, tbl):
        tbl.write("k1", "v1")
        assert tbl.key == "store/db/tbl.json"
        assert json.loads(tbl.client.read_bytes(tbl.key))["k1"]["data"] == "v1"

    def test_write_upserts_existing_key(self, tbl):
        tbl.write("k1", "v1")
        tbl.write("k1", "v2")
        assert tbl.read("k1") == "v2"

    def test_write_preserves_other_keys(self, tbl):
        tbl.write("k1", "v1")
        tbl.write("k2", "v2")
        assert tbl.read("k1") == "v1"
        assert tbl.read("k2") == "v2"

    def test_read_missing_key_returns_none(self, tbl):
        tbl.write("k1", "v1")
        assert tbl.read("missing") is None

    def test_read_missing_object_returns_none(self, tbl):
        assert tbl.read("k1") is None

    def test_read_with_no_key_returns_unwrapped_dict_of_all_data(self, tbl):
        tbl.write("k1", "v1")
        tbl.write("k2", "v2")
        assert tbl.read() == {"k1": "v1", "k2": "v2"}

    def test_non_ascii_data_round_trips(self, tbl):
        tbl.write("k1", {"name": "数据"})
        assert tbl.read("k1") == {"name": "数据"}


class TestS3StoreTableWriteErrorHandling:
    def test_write_failure_non_strict_does_not_raise(self, tbl, monkeypatch):
        monkeypatch.setattr(S3Client, "write_bytes", MagicMock(side_effect=OSError("network error")))
        tbl.write("k1", "v1")

    def test_write_failure_strict_raises(self, tbl, monkeypatch):
        monkeypatch.setattr(S3Client, "write_bytes", MagicMock(side_effect=OSError("network error")))
        with pytest.raises(OSError):
            tbl.write("k1", "v1", strict=True)


class TestS3StoreTableDelete:
    def test_deletes_existing_key(self, tbl):
        tbl.write("k1", "v1")
        tbl.write("k2", "v2")
        tbl.delete("k1")
        assert tbl.read("k1") is None
        assert tbl.read("k2") == "v2"

    def test_missing_key_non_strict_does_nothing(self, tbl):
        tbl.write("k1", "v1")
        tbl.delete("missing")
        assert tbl.read("k1") == "v1"

    def test_missing_key_strict_raises_key_error(self, tbl):
        tbl.write("k1", "v1")
        with pytest.raises(KeyError):
            tbl.delete("missing", strict=True)

    def test_missing_object_non_strict_does_nothing(self, tbl):
        tbl.delete("missing")

    def test_missing_object_strict_raises(self, tbl):
        with pytest.raises(Exception):
            tbl.delete("missing", strict=True)


class TestS3StoreTableLoadContentErrorHandling:
    def test_corrupted_json_non_strict_read_returns_none(self, tbl):
        tbl.client.write_bytes(tbl.key, b"not valid json")
        assert tbl.read("k1") is None

    def test_corrupted_json_strict_read_raises(self, tbl):
        tbl.client.write_bytes(tbl.key, b"not valid json")
        with pytest.raises(json.JSONDecodeError):
            tbl.read("k1", strict=True)

    def test_corrupted_json_is_not_overwritten_by_write(self, tbl):
        tbl.client.write_bytes(tbl.key, b"not valid json")
        tbl.write("k1", "v1")
        assert tbl.client.read_bytes(tbl.key) == b"not valid json"


class TestS3StoreTableExport:
    def test_export_includes_identity_name(self, tbl):
        assert tbl.export()["identity"] == tbl.identity.name

    def test_export_includes_name_and_tags(self, tbl):
        _result = tbl.export()
        assert _result["name"] == tbl.name
        assert _result["tags"]["name"] == tbl.name


class TestS3StoreTableTTL:
    def test_ttl_hours_defaults_to_none(self, tbl):
        assert tbl.ttl_hours is None
        assert tbl.ttl_seconds is None

    def test_ttl_hours_is_converted_to_ttl_seconds(self, store):
        _tbl = store.database("db").table("tbl", ttl_hours=2)
        assert _tbl.ttl_hours == 2
        assert _tbl.ttl_seconds == 7200.0

    def test_write_records_table_ttl_seconds_in_envelope(self, store):
        _tbl = store.database("db").table("tbl", ttl_hours=1)
        _tbl.write("k1", "v1")
        assert json.loads(_tbl.client.read_bytes(_tbl.key))["k1"]["ttl"] == 3600.0

    def test_write_uses_utc_timestamp(self, tbl, monkeypatch):
        _original = IClock.current_timestamp
        _captured: dict = {}

        def _spy(timezone=None):
            _captured["timezone"] = timezone
            return _original(timezone=timezone)

        monkeypatch.setattr(IClock, "current_timestamp", staticmethod(_spy))
        tbl.write("k1", "v1")
        assert _captured["timezone"] == "UTC"


class TestS3StoreTableExpire:
    def test_expire_without_ttl_never_removes_keys(self, tbl):
        tbl.write("k1", "v1")
        tbl.expire()
        assert tbl.read("k1") == "v1"

    def test_expire_removes_only_expired_keys(self, tbl):
        tbl.write("alive", "v1")
        tbl.write("dead", "v2")
        _content = json.loads(tbl.client.read_bytes(tbl.key))
        _content["dead"]["ttl"] = 1.0
        _content["dead"]["written_at"] -= 1000.0
        tbl.client.write_bytes(tbl.key, json.dumps(_content).encode("utf-8"))

        tbl.expire()

        assert tbl.read("alive") == "v1"
        assert tbl.read("dead") is None

    def test_expire_on_missing_object_does_not_create_it(self, tbl):
        tbl.expire()
        with pytest.raises(FileNotFoundError):
            tbl.client.read_bytes(tbl.key)

    def test_expire_on_corrupted_json_raises(self, tbl):
        tbl.client.write_bytes(tbl.key, b"not valid json")
        with pytest.raises(json.JSONDecodeError):
            tbl.expire()


class TestS3StoreTableMaxItems:
    @staticmethod
    def _tick(monkeypatch):
        _counter = iter(range(1, 10_000))
        monkeypatch.setattr(IClock, "current_timestamp", lambda timezone=None: float(next(_counter)))

    def test_max_items_defaults_to_none_and_keeps_all(self, store, monkeypatch):
        self._tick(monkeypatch)
        _tbl = store.table("db", "tbl")
        for i in range(5):
            _tbl.write(f"k{i}", i)
        assert _tbl.max_items is None
        assert len(_tbl.read()) == 5

    def test_write_drops_oldest_beyond_max_items(self, store, monkeypatch):
        self._tick(monkeypatch)
        _tbl = store.table("db", "tbl", max_items=2)
        _tbl.write("k1", 1)
        _tbl.write("k2", 2)
        _tbl.write("k3", 3)
        assert _tbl.read() == {"k2": 2, "k3": 3}

    def test_updating_existing_key_does_not_evict_and_refreshes_age(self, store, monkeypatch):
        self._tick(monkeypatch)
        _tbl = store.table("db", "tbl", max_items=2)
        _tbl.write("k1", 1)
        _tbl.write("k2", 2)
        _tbl.write("k1", 10)
        assert _tbl.read() == {"k1": 10, "k2": 2}
        _tbl.write("k3", 3)
        assert _tbl.read() == {"k1": 10, "k3": 3}

    def test_write_batch_keeps_newest_items(self, store, monkeypatch):
        self._tick(monkeypatch)
        _tbl = store.table("db", "tbl", max_items=2)
        _tbl.write("old", 0)
        _tbl.write_batch({"a": 1, "b": 2})
        assert _tbl.read() == {"a": 1, "b": 2}

    def test_write_batch_larger_than_max_items_keeps_latest_entries(self, store, monkeypatch):
        self._tick(monkeypatch)
        _tbl = store.table("db", "tbl", max_items=2)
        _tbl.write_batch({"a": 1, "b": 2, "c": 3})
        assert _tbl.read() == {"b": 2, "c": 3}
