from __future__ import annotations

import os
import secrets
from pathlib import Path

from app.protocol.storage.object_info import ObjectInfo

_TMP_SUFFIX = ".tmp"


class LocalStorage:
    """
    A `Storage` on the local file system.

    A put writes a sibling file ending with ".tmp", syncs it, then renames it over the target,
    the temporary files are never listed.

    Args:
    ----------
        root (Path | str):
            Vault root, created when missing.

    Methods:
    ----------
        list_objects(path: str) -> list[ObjectInfo]:
            Every object under the folder path, recursive and sorted by location.
        get(location: str) -> bytes:
            Content of an object.
        put(location: str, data: bytes) -> None:
            Store an object atomically.
        delete(location: str) -> None:
            Remove an object, a missing one is not an error.
        exists(location: str) -> bool:
            Whether the object exists.

    Raises:
    ----------
        ValueError: A location or path is empty, absolute or climbs out of the root.

    """

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def list_objects(self, path: str) -> list[ObjectInfo]:
        _base: Path = self.root
        if path.strip("/"):
            _base = self._resolve(path.rstrip("/"))
        if not _base.is_dir():
            return []

        _found: list[ObjectInfo] = []
        for _dir, _, _files in os.walk(_base):
            for _name in _files:
                # A put in progress, not an object yet
                if _name.endswith(_TMP_SUFFIX):
                    continue
                _file: Path = Path(_dir) / _name
                # A concurrent delete may remove the file after the walk saw it
                try:
                    _size: int = _file.stat().st_size
                except FileNotFoundError:
                    continue
                _location: str = _file.relative_to(self.root).as_posix()
                _found.append(ObjectInfo(location=_location, bytes=_size))
        return sorted(_found, key=lambda _o: _o.location)

    def get(self, location: str) -> bytes:
        return self._resolve(location).read_bytes()

    def put(self, location: str, data: bytes) -> None:
        _target = self._resolve(location)
        _target.parent.mkdir(parents=True, exist_ok=True)
        _tmp = _target.with_name(f"{_target.name}.{secrets.token_hex(4)}{_TMP_SUFFIX}")
        try:
            with open(_tmp, "wb") as _f:
                _f.write(data)
                _f.flush()
                os.fsync(_f.fileno())
            os.replace(_tmp, _target)
        finally:
            _tmp.unlink(missing_ok=True)

    def delete(self, location: str) -> None:
        self._resolve(location).unlink(missing_ok=True)

    def exists(self, location: str) -> bool:
        return self._resolve(location).is_file()

    def _resolve(self, address: str) -> Path:
        _segments: list[str] = address.split("/")
        _has_bad_segment: bool = any(_s in ("", ".", "..") for _s in _segments)
        if not address or address.startswith("/") or _has_bad_segment:
            raise ValueError(f"LocalStorage: invalid address {address!r}")
        return self.root.joinpath(*_segments)
