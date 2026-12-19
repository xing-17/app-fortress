from __future__ import annotations

import pytest

from app.protocol import ObjectInfo, Storage
from app.resource._client.local.client import LocalObjectClient
from app.resource.vault.object_storage import ObjectStorage


@pytest.fixture
def storage(tmp_path):
    return ObjectStorage(LocalObjectClient(tmp_path / "lake"))


class TestObjectStorageOnLocalDirectory:
    def test_satisfies_the_storage_protocol(self, storage):
        assert isinstance(storage, Storage)

    def test_put_then_get(self, storage):
        storage.put("a/b/c.bin", b"hello")
        assert storage.get("a/b/c.bin") == b"hello"
        assert storage.exists("a/b/c.bin")

    def test_get_missing_raises(self, storage):
        with pytest.raises(FileNotFoundError):
            storage.get("missing.bin")

    def test_exists_is_false_for_missing_and_for_a_directory(self, storage):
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

    def test_list_does_not_match_a_sibling_with_the_same_prefix(self, storage):
        storage.put("year=2023/a.bin", b"1")
        storage.put("year=20230/a.bin", b"1")
        assert [o.location for o in storage.list_objects("year=2023")] == ["year=2023/a.bin"]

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

    def test_nothing_is_written_outside_the_root(self, storage, tmp_path):
        with pytest.raises(ValueError):
            storage.put("../escape.bin", b"1")
        assert not (tmp_path / "escape.bin").exists()
