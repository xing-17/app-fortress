from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from .store._common._database import BaseDatabase
from .store._common._factory import StoreFactory
from .store._common._store import BaseStore
from .store._common._table import BaseTable
from .store.file.store import FileStore

if TYPE_CHECKING:
    from .store.oss.store import OSSStore

# Needs the optional aliyun SDK, so it is resolved on first access.
_LAZY: dict[str, str] = {
    "OSSStore": ".store.oss.store",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        return getattr(import_module(_LAZY[name], __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BaseStore",
    "StoreFactory",
    "FileStore",
    "OSSStore",
    "BaseDatabase",
    "BaseTable",
]
