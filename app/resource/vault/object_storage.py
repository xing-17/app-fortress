from __future__ import annotations

from typing import Any, Protocol

from app.protocol.storage.object_info import ObjectInfo


class ObjectClient(Protocol):
    """The calls `ObjectStorage` makes on a bucket client, `S3Client`, `OSSClient` and `LocalObjectClient` fit."""

    def write_bytes(self, key: str, data: bytes) -> None: ...

    def read_bytes(
        self,
        key: str,
    ) -> bytes: ...

    def list_objects(self, prefix: str = "") -> list[dict[str, Any]]: ...

    def get_object(
        self,
        key: str,
    ) -> dict[str, Any] | None: ...

    def delete_object(
        self,
        key: str,
    ) -> None: ...


class ObjectStorage:
    """
    A `Storage` on a bucket of an object store (S3, OSS) or a local directory, the vault root is a key prefix.

    A put is a single write, the client makes it atomic, a reader sees the whole object or none of it.

    Args:
    ----------
        client (ObjectClient):
            Client of the bucket.
        prefix (str):
            Key prefix of the vault root, slashes at both ends are ignored, empty means the bucket root.

    Methods:
    ----------
        list_objects(path: str,) -> list[ObjectInfo]:
            Every object under the folder path, recursive and sorted by location.
        get(location: str,) -> bytes:
            Content of an object, raises FileNotFoundError when it does not exist.
        put(location: str, data: bytes) -> None:
            Store an object atomically.
        delete(location: str,) -> None:
            Remove an object, a missing one is not an error.
        exists(location: str,) -> bool:
            Whether the object exists.

    Raises:
    ----------
        ValueError: A location or path is empty, absolute or climbs out of the root.

    """

    def __init__(self, client: ObjectClient, prefix: str = "") -> None:
        self.client = client
        self.prefix: str = prefix.strip("/")

    def list_objects(
        self,
        path: str,
    ) -> list[ObjectInfo]:
        _folder: str = path.strip("/")
        if _folder:
            _folder = self._key(_folder) + "/"
        elif self.prefix:
            _folder = self.prefix + "/"

        _found: list[ObjectInfo] = []
        for _o in self.client.list_objects(prefix=_folder):
            _key: str = _o["key"]
            # A folder placeholder some consoles create is not an object of the vault
            if _key.endswith("/"):
                continue
            _found.append(ObjectInfo(location=self._location(_key), bytes=_o["size"] or 0))
        return sorted(_found, key=lambda _o: _o.location)

    def get(
        self,
        location: str,
    ) -> bytes:
        return self.client.read_bytes(self._key(location))

    def put(self, location: str, data: bytes) -> None:
        self.client.write_bytes(self._key(location), data)

    def delete(
        self,
        location: str,
    ) -> None:
        self.client.delete_object(self._key(location))

    def exists(
        self,
        location: str,
    ) -> bool:
        try:
            self.client.get_object(self._key(location))
        except FileNotFoundError:
            return False
        return True

    def _key(
        self,
        address: str,
    ) -> str:
        _segments: list[str] = address.split("/")
        _has_bad_segment: bool = any(_s in ("", ".", "..") for _s in _segments)
        if not address or address.startswith("/") or _has_bad_segment:
            raise ValueError(f"ObjectStorage: invalid address {address!r}")
        return f"{self.prefix}/{address}" if self.prefix else address

    def _location(
        self,
        key: str,
    ) -> str:
        return key[len(self.prefix) + 1 :] if self.prefix else key
