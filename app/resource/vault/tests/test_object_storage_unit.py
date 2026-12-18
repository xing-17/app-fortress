from __future__ import annotations

import io

import boto3
import polars as pl
import pytest
from moto import mock_aws

from app.internal.constant.awsidentitytype import AWSIdentityType
from app.protocol import AssetLayout, AssetRead, AssetWrite, Kind, ObjectInfo, Run, Storage, WriteMode
from app.resource._client.s3.client import S3Client
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.vault.object_storage import ObjectStorage

_BUCKET = "fortress-test-bucket"
_REGION = "us-east-1"
R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")


@pytest.fixture(autouse=True)
def _reset_state():
    S3Client.reset()
    AWSIdentity._sessions.clear()
    yield
    S3Client.reset()
    AWSIdentity._sessions.clear()


@pytest.fixture
def bucket():
    with mock_aws():
        boto3.client(
            "s3", region_name=_REGION, aws_access_key_id="testing", aws_secret_access_key="testing"
        ).create_bucket(Bucket=_BUCKET)
        yield S3Client(
            bucket=_BUCKET,
            region=_REGION,
            identity=AWSIdentity(
                name="t", type=AWSIdentityType.AK, access_key_id="testing", secret_access_key="testing"
            ),
        )


@pytest.fixture(params=["", "lake", "/a/b/"], ids=["bucket-root", "prefix", "nested-prefix"])
def storage(request, bucket):
    return ObjectStorage(bucket, request.param)


def _keys(bucket):
    return [o["key"] for o in bucket.list_objects()]


class TestObjectStorage:
    def test_satisfies_the_storage_protocol(self, storage):
        assert isinstance(storage, Storage)

    def test_put_then_get(self, storage):
        storage.put("a/b/c.bin", b"hello")
        assert storage.get("a/b/c.bin") == b"hello"
        assert storage.exists("a/b/c.bin")

    def test_put_overwrites(self, storage):
        storage.put("a.bin", b"1")
        storage.put("a.bin", b"22")
        assert storage.get("a.bin") == b"22"

    def test_get_missing_raises(self, storage):
        with pytest.raises(FileNotFoundError):
            storage.get("missing.bin")

    def test_exists_is_false_for_missing_and_for_a_folder(self, storage):
        storage.put("d/x.bin", b"1")
        assert not storage.exists("missing.bin")
        assert not storage.exists("d")

    def test_delete_removes_and_tolerates_missing(self, storage):
        storage.put("a.bin", b"1")
        storage.delete("a.bin")
        storage.delete("a.bin")
        assert not storage.exists("a.bin")

    def test_list_is_recursive_sorted_and_sized(self, storage):
        storage.put("d/b.bin", b"22")
        storage.put("d/a/c.bin", b"1")
        storage.put("e/x.bin", b"1")
        assert storage.list_objects("d") == [
            ObjectInfo(location="d/a/c.bin", bytes=1),
            ObjectInfo(location="d/b.bin", bytes=2),
        ]

    def test_list_accepts_a_trailing_slash_and_the_root(self, storage):
        storage.put("d/a.bin", b"1")
        assert [o.location for o in storage.list_objects("d/")] == ["d/a.bin"]
        assert [o.location for o in storage.list_objects("")] == ["d/a.bin"]

    def test_list_of_a_missing_folder_is_empty(self, storage):
        assert storage.list_objects("nothing/here") == []

    def test_list_does_not_match_a_sibling_with_the_same_prefix(self, storage):
        storage.put("year=2023/a.bin", b"1")
        storage.put("year=20230/a.bin", b"1")
        assert [o.location for o in storage.list_objects("year=2023")] == ["year=2023/a.bin"]

    def test_list_covers_more_than_one_page(self, storage):
        for _i in range(1005):
            storage.put(f"d/{_i:04d}.bin", b"1")
        assert len(storage.list_objects("d")) == 1005

    def test_folder_placeholders_are_not_listed(self, storage, bucket):
        storage.put("d/a.bin", b"1")
        bucket.write_bytes(f"{storage.prefix}/d/".lstrip("/"), b"")
        assert [o.location for o in storage.list_objects("d")] == ["d/a.bin"]

    @pytest.mark.parametrize("address", ["", "/abs", "../x", "a/../../x", "a//b", "a/./b", "a/"])
    def test_unsafe_addresses_are_rejected(self, storage, address):
        for call in (
            lambda: storage.put(address, b"1"),
            lambda: storage.get(address),
            lambda: storage.delete(address),
            lambda: storage.exists(address),
        ):
            with pytest.raises(ValueError):
                call()

    def test_unsafe_list_prefix_is_rejected(self, storage):
        with pytest.raises(ValueError):
            storage.list_objects("../")


class TestPrefix:
    def test_objects_live_under_the_prefix(self, bucket):
        ObjectStorage(bucket, "/lake/").put("a/b.bin", b"1")
        assert _keys(bucket) == ["lake/a/b.bin"]

    def test_an_empty_prefix_is_the_bucket_root(self, bucket):
        ObjectStorage(bucket).put("a/b.bin", b"1")
        assert _keys(bucket) == ["a/b.bin"]

    def test_two_vaults_in_one_bucket_do_not_see_each_other(self, bucket):
        one, two = ObjectStorage(bucket, "one"), ObjectStorage(bucket, "one2")
        one.put("a.bin", b"1")
        two.put("a.bin", b"2")
        assert [o.location for o in one.list_objects("")] == ["a.bin"]
        assert one.get("a.bin") == b"1"
        assert [o.bytes for o in two.list_objects("")] == [1]


class TestAssetOnObjectStorage:
    @pytest.fixture
    def layout(self):
        return AssetLayout(source="abs", dataset="cpi")

    @pytest.fixture
    def asset_storage(self, bucket):
        return ObjectStorage(bucket, "lake")

    def test_overwrite_replaces_the_partition_and_reads_back(self, asset_storage, layout):
        writer = AssetWrite(asset_storage, layout, ["year"])
        reader = AssetRead(asset_storage, layout, ["year"])
        frame = pl.DataFrame({"year": ["2024", "2024"], "value": [1, 2]})

        writer.write(frame, R1, WriteMode.OVERWRITE)
        writer.write(frame.with_columns(value=pl.col("value") * 10), R2, WriteMode.OVERWRITE)

        assert sorted(reader.read()["value"].to_list()) == [10, 20]
        _files = [o.location for o in asset_storage.list_objects(layout.kind_path(Kind.PARTITIONS))]
        assert not any(R1.run_id in _f for _f in _files)
        assert any(R2.run_id in _f for _f in _files)

    def test_stored_parquet_is_a_plain_object(self, asset_storage, layout):
        writer = AssetWrite(asset_storage, layout, ["year"])
        health = writer.write(pl.DataFrame({"year": ["2024"], "value": [1]}), R1, WriteMode.APPEND)[0]
        assert pl.read_parquet(io.BytesIO(asset_storage.get(health.location)))["value"].to_list() == [1]
