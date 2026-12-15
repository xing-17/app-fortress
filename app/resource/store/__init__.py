from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from app.resource.store._common._database import BaseDatabase
from app.resource.store._common._factory import StoreFactory
from app.resource.store._common._store import BaseStore
from app.resource.store._common._table import BaseTable
from app.resource.store.file.store import FileStore

if TYPE_CHECKING:
    from app.resource.store.oss.store import OSSStore

# Needs the optional aliyun SDK, so it is resolved on first access.
_LAZY: dict[str, str] = {
    "OSSStore": "app.resource.store.oss.store",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        return getattr(import_module(_LAZY[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BaseStore",
    "BaseDatabase",
    "BaseTable",
    "StoreFactory",
    "FileStore",
    "OSSStore",
]
