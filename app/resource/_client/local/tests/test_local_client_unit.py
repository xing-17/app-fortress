from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from app.resource._client.local.client import LocalObjectClient


def _set_mtime(path: Path, timestamp: float) -> None:
    os.utime(path, (timestamp, timestamp))


@pytest.fixture
def client(tmp_path):
    return LocalObjectClient(tmp_path / "bucket")


def _keys(client: LocalObjectClient, **kwargs) -> list[str]:
    return [o["key"] for o in client.list_objects(**kwargs)]


class TestRoot:
    def test_root_is_created(self, tmp_path):
        LocalObjectClient(tmp_path / "a" / "b")
        assert (tmp_path / "a" / "b").is_dir()


class TestWriteRead:
    def test_write_then_read_creates_parents(self, client):
        client.write_bytes("a/b/c.bin", b"hello")
        assert client.read_bytes("a/b/c.bin") == b"hello"
        assert (client.root / "a" / "b" / "c.bin").is_file()

    def test_write_overwrites(self, client):
        client.write_bytes("a.bin", b"1")
        client.write_bytes("a.bin", b"22")
        assert client.read_bytes("a.bin") == b"22"

    def test_write_empty_bytes(self, client):
        client.write_bytes("a.bin", b"")
        assert client.read_bytes("a.bin") == b""

    def test_write_leaves_no_temporary_file(self, client):
        client.write_bytes("d/a.bin", b"1")
        assert [p.name for p in (client.root / "d").iterdir()] == ["a.bin"]

    def test_read_missing_raises_file_not_found(self, client):
        with pytest.raises(FileNotFoundError):
            client.read_bytes("missing.bin")


class TestGetObject:
    def test_reports_key_size_and_mtime(self, client):
        client.write_bytes("a.bin", b"payload")
        _set_mtime(client.root / "a.bin", 1_000_000)
        assert client.get_object("a.bin") == {"key": "a.bin", "size": 7, "last_modified": 1_000_000}

    def test_missing_raises_file_not_found(self, client):
        with pytest.raises(FileNotFoundError):
            client.get_object("missing.bin")

    def test_folder_raises_file_not_found(self, client):
        client.write_bytes("d/x.bin", b"1")
        with pytest.raises(FileNotFoundError):
            client.get_object("d")


class TestDeleteObject:
    def test_removes_and_tolerates_missing(self, client):
        client.write_bytes("a.bin", b"1")
        client.delete_object("a.bin")
        client.delete_object("a.bin")
        assert _keys(client) == []


class TestListObjects:
    def test_empty_bucket(self, client):
        assert client.list_objects() == []

    def test_is_recursive_sorted_and_sized(self, client):
        client.write_bytes("d/b.bin", b"22")
        client.write_bytes("d/a/c.bin", b"1")
        client.write_bytes("e/x.bin", b"1")
        assert [(o["key"], o["size"]) for o in client.list_objects("d/")] == [("d/a/c.bin", 1), ("d/b.bin", 2)]

    def test_entry_shape(self, client):
        client.write_bytes("a.bin", b"1")
        assert client.list_objects()[0].keys() == {"key", "size", "last_modified"}

    def test_prefix_is_a_string_prefix(self, client):
        client.write_bytes("year=2023/a.bin", b"1")
        client.write_bytes("year=20230/a.bin", b"1")
        client.write_bytes("yearly.bin", b"1")
        assert _keys(client, prefix="year=2023/") == ["year=2023/a.bin"]
        assert _keys(client, prefix="year=2023") == ["year=2023/a.bin", "year=20230/a.bin"]
        assert _keys(client, prefix="year") == ["year=2023/a.bin", "year=20230/a.bin", "yearly.bin"]

    def test_missing_prefix_is_empty(self, client):
        assert client.list_objects("nothing/here/") == []

    def test_temporary_files_are_not_listed(self, client):
        client.write_bytes("d/a.bin", b"1")
        (client.root / "d" / "half.bin.ab12.tmp").write_bytes(b"x")
        assert _keys(client, prefix="d/") == ["d/a.bin"]

    def test_a_file_deleted_during_the_listing_is_skipped(self, client, monkeypatch):
        client.write_bytes("d/a.bin", b"1")
        client.write_bytes("d/b.bin", b"22")
        real_stat = Path.stat

        def stat(self, *args, **kwargs):
            if self.name == "a.bin":
                raise FileNotFoundError(self)
            return real_stat(self, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", stat)
        assert _keys(client, prefix="d/") == ["d/b.bin"]

    def test_pattern_matches_the_key(self, client):
        client.write_bytes("d/a.csv", b"1")
        client.write_bytes("d/b.bin", b"1")
        assert _keys(client, pattern="*.csv") == ["d/a.csv"]

    def test_recursive_false_lists_direct_children_only(self, client):
        client.write_bytes("top.bin", b"1")
        client.write_bytes("sub/nested.bin", b"1")
        assert _keys(client, recursive=False) == ["top.bin"]
        assert _keys(client, prefix="sub/", recursive=False) == ["sub/nested.bin"]


class TestListObjectsSinceUntil:
    @pytest.fixture
    def timed(self, client):
        for _name, _ts in (("old", 1_000_000), ("mid", 2_000_000), ("new", 3_000_000)):
            client.write_bytes(f"{_name}.bin", b"x")
            _set_mtime(client.root / f"{_name}.bin", _ts)
        return client

    def test_since_excludes_older(self, timed):
        assert _keys(timed, since=1_500_000) == ["mid.bin", "new.bin"]

    def test_until_excludes_newer(self, timed):
        assert _keys(timed, until=2_500_000) == ["mid.bin", "old.bin"]

    def test_since_and_until_select_the_middle(self, timed):
        assert _keys(timed, since=1_500_000, until=2_500_000) == ["mid.bin"]

    def test_bounds_are_inclusive(self, timed):
        assert _keys(timed, since=2_000_000, until=2_000_000) == ["mid.bin"]

    def test_datetime_bounds_are_converted(self, timed):
        _bound = datetime.fromtimestamp(1_500_000)
        assert _keys(timed, since=_bound) == ["mid.bin", "new.bin"]
        assert _keys(timed, until=_bound) == ["old.bin"]


class TestListFolders:
    def test_empty_bucket(self, client):
        assert client.list_folders() == []

    def test_lists_nested_folders_with_a_trailing_slash(self, client):
        client.write_bytes("a/b/x.bin", b"1")
        client.write_bytes("c/y.bin", b"1")
        assert client.list_folders() == [{"prefix": "a/"}, {"prefix": "a/b/"}, {"prefix": "c/"}]

    def test_recursive_false_lists_direct_children_only(self, client):
        client.write_bytes("a/b/x.bin", b"1")
        assert client.list_folders(recursive=False) == [{"prefix": "a/"}]
        assert client.list_folders("a/", recursive=False) == [{"prefix": "a/b/"}]

    def test_pattern_matches_the_prefix(self, client):
        client.write_bytes("a/x.bin", b"1")
        client.write_bytes("b/x.bin", b"1")
        assert client.list_folders(pattern="b*") == [{"prefix": "b/"}]
