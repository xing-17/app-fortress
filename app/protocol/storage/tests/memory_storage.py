from __future__ import annotations

import threading

from app.protocol.storage.object_info import ObjectInfo


class MemoryStorage:
    """A `Storage` in a dict, what the protocol tests run on."""

    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}
        self._lock = threading.Lock()

    def list_objects(self, path: str) -> list[ObjectInfo]:
        _folder: str = path.strip("/")
        _prefix: str = f"{_folder}/" if _folder else ""
        with self._lock:
            _items = list(self._objects.items())
        return sorted(
            (ObjectInfo(location=_k, bytes=len(_v)) for _k, _v in _items if _k.startswith(_prefix)),
            key=lambda _o: _o.location,
        )

    def get(self, location: str) -> bytes:
        with self._lock:
            if location not in self._objects:
                raise FileNotFoundError(location)
            return self._objects[location]

    def put(self, location: str, data: bytes) -> None:
        with self._lock:
            self._objects[location] = data

    def delete(self, location: str) -> None:
        with self._lock:
            self._objects.pop(location, None)

    def exists(self, location: str) -> bool:
        with self._lock:
            return location in self._objects
