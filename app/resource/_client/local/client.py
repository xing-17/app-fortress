from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from app.internal.util.clock import IClock

_TMP_SUFFIX = ".tmp"


class LocalObjectClient:
    """
    A directory used like a bucket, same calls as `S3Client` and `OSSClient`, keys are "/" paths under the root.

    A write goes to a sibling file ending with ".tmp", is synced, then renamed over the target;
    the temporary files are never listed.

    Args:
    ----------
        root (Path | str):
            Directory acting as the bucket, created when missing.

    Methods:
    ----------
        write_bytes(key, data) -> None:
            Write an object atomically, creating parent directories as needed.
        read_bytes(key) -> bytes:
            Read an object, raises FileNotFoundError when it does not exist.
        list_objects(prefix="", pattern=None, since=None, until=None, recursive=True) -> list[dict[str, Any]]:
            List objects whose key starts with the prefix, sorted by key.
            When recursive is False, only the objects directly under the prefix are listed.
        list_folders(prefix="", pattern=None, recursive=True) -> list[dict[str, Any]]:
            List folders (a "prefix" ending with "/") whose key starts with the prefix, sorted by prefix.
        get_object(key) -> dict[str, Any]:
            Get metadata of one object; raises FileNotFoundError when the key is missing or is a folder.
        delete_object(key) -> None:
            Delete the object at key, a missing one is not an error.

    Example:
    ----------
        >>> client = LocalObjectClient("/data/vault")
        >>> client.write_bytes("path/to/key", b"hello world")

    """

    def __init__(
        self,
        root: Path | str,
    ) -> None:
        self.root: Path = Path(root).expanduser().resolve()
        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def write_bytes(
        self,
        key: str,
        data: bytes,
    ) -> None:
        _target: Path = self._path(key)
        _target.parent.mkdir(parents=True, exist_ok=True)
        _tmp: Path = _target.with_name(f"{_target.name}.{secrets.token_hex(4)}{_TMP_SUFFIX}")
        try:
            with open(_tmp, "wb") as _f:
                _f.write(data)
                _f.flush()
                os.fsync(_f.fileno())
            os.replace(_tmp, _target)
        finally:
            _tmp.unlink(missing_ok=True)

    def read_bytes(
        self,
        key: str,
    ) -> bytes:
        return self._path(key).read_bytes()

    def list_objects(
        self,
        prefix: str = "",
        pattern: str | None = None,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
        recursive: bool = True,
    ) -> list[dict[str, Any]]:
        if isinstance(since, datetime):
            since = IClock.from_datetime(since, timezone="UTC").timestamp()
        if isinstance(until, datetime):
            until = IClock.from_datetime(until, timezone="UTC").timestamp()

        _found: list[dict[str, Any]] = []
        for _dir, _, _names in self._walk(prefix, recursive):
            for _name in _names:
                # A write in progress, not an object yet
                if _name.endswith(_TMP_SUFFIX):
                    continue
                _file: Path = _dir / _name
                _key: str = _file.relative_to(self.root).as_posix()
                if not _key.startswith(prefix):
                    continue
                if pattern and not fnmatchcase(_key, pattern):
                    continue
                # A concurrent delete may remove the file after the walk saw it
                try:
                    _stat: os.stat_result = _file.stat()
                except FileNotFoundError:
                    continue
                if since is not None and _stat.st_mtime < since:
                    continue
                if until is not None and _stat.st_mtime > until:
                    continue
                _found.append({"key": _key, "size": _stat.st_size, "last_modified": _stat.st_mtime})
        return sorted(_found, key=lambda x: x["key"])

    def list_folders(
        self,
        prefix: str = "",
        pattern: str | None = None,
        recursive: bool = True,
    ) -> list[dict[str, Any]]:
        _found: list[dict[str, Any]] = []
        for _dir, _names, _ in self._walk(prefix, recursive):
            for _name in _names:
                _folder: str = (_dir / _name).relative_to(self.root).as_posix() + "/"
                if not _folder.startswith(prefix):
                    continue
                if pattern and not fnmatchcase(_folder, pattern):
                    continue
                _found.append({"prefix": _folder})
        return sorted(
            _found,
            key=lambda x: x["prefix"],
        )

    def get_object(
        self,
        key: str,
    ) -> dict[str, Any]:
        _file: Path = self._path(key)
        if not _file.is_file():
            raise FileNotFoundError(key)
        _stat: os.stat_result = _file.stat()
        return {
            "key": key,
            "size": _stat.st_size,
            "last_modified": _stat.st_mtime,
        }

    def delete_object(
        self,
        key: str,
    ) -> None:
        self._path(key).unlink(missing_ok=True)

    def _path(
        self,
        key: str,
    ) -> Path:
        return self.root.joinpath(*key.split("/"))

    def _walk(
        self,
        prefix: str,
        recursive: bool,
    ) -> Iterator[tuple[Path, list[str], list[str]]]:
        # The folder part of the prefix bounds the walk, the name part is matched by the caller
        _folder: str = prefix.rpartition("/")[0]
        _base: Path = self._path(_folder) if _folder else self.root
        if not _base.is_dir():
            return
        for _dir, _dirs, _files in os.walk(_base):
            yield Path(_dir), _dirs, _files
            if not recursive:
                _dirs.clear()
