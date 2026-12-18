from __future__ import annotations

import pytest

from app.protocol import LocalStorage, ObjectInfo, Storage


class TestLocalStorage:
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

    def test_a_file_deleted_during_the_listing_is_skipped(self, storage, monkeypatch):
        storage.put("d/a.bin", b"1")
        storage.put("d/b.bin", b"22")
        real_stat = type(storage.root).stat

        def stat(self, *args, **kwargs):
            if self.name == "a.bin":
                raise FileNotFoundError(self)
            return real_stat(self, *args, **kwargs)

        monkeypatch.setattr(type(storage.root), "stat", stat)
        assert [o.location for o in storage.list_objects("d")] == ["d/b.bin"]

    def test_list_of_a_missing_directory_is_empty(self, storage):
        assert storage.list_objects("nothing/here") == []

    def test_list_does_not_match_a_sibling_with_the_same_prefix(self, storage):
        storage.put("year=2023/a.bin", b"1")
        storage.put("year=20230/a.bin", b"1")
        assert [o.location for o in storage.list_objects("year=2023")] == ["year=2023/a.bin"]

    def test_temporary_files_are_not_listed_and_not_left_behind(self, storage, tmp_path):
        storage.put("d/a.bin", b"1")
        (tmp_path / "lake" / "d" / "half.bin.ab12.tmp").write_bytes(b"x")
        assert [o.location for o in storage.list_objects("d")] == ["d/a.bin"]
        storage.put("d/b.bin", b"1")
        assert sorted(p.name for p in (tmp_path / "lake" / "d").iterdir()) == ["a.bin", "b.bin", "half.bin.ab12.tmp"]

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

    def test_root_is_created(self, tmp_path):
        LocalStorage(tmp_path / "a" / "b")
        assert (tmp_path / "a" / "b").is_dir()

    def test_nothing_is_written_outside_the_root(self, storage, tmp_path):
        with pytest.raises(ValueError):
            storage.put("../escape.bin", b"1")
        assert not (tmp_path / "escape.bin").exists()
