from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.protocol.storage.object_info import ObjectInfo


@runtime_checkable
class Storage(Protocol):
    """
    What the protocol needs from a place that holds a vault, implemented by an asset.

    Every location is the address of a file and every path the address of a folder, both are relative to
    the vault root and use "/".

    Methods:
    ----------
        list_objects(path: str) -> list[ObjectInfo]:
            Every object under the folder path, recursive and sorted by location.
        get(location: str) -> bytes:
            Content of an object, raises FileNotFoundError when it does not exist.
        put(location: str, data: bytes) -> None:
            Store an object atomically, a reader sees the whole object or none of it.
        delete(location: str) -> None:
            Remove an object, a missing one is not an error.
        exists(location: str) -> bool:
            Whether the object exists.

    """

    def list_objects(self, path: str) -> list[ObjectInfo]: ...

    def get(self, location: str) -> bytes: ...

    def put(self, location: str, data: bytes) -> None: ...

    def delete(self, location: str) -> None: ...

    def exists(self, location: str) -> bool: ...
