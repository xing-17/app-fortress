from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from .local.client import LocalObjectClient
from .web.client import WebClient

if TYPE_CHECKING:
    from .fc.client import FCClient
    from .oss.client import OSSClient

# Need the optional aliyun SDK, so they are resolved on first access.
_LAZY: dict[str, str] = {
    "FCClient": ".fc.client",
    "OSSClient": ".oss.client",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        return getattr(import_module(_LAZY[name], __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "FCClient",
    "LocalObjectClient",
    "OSSClient",
    "WebClient",
]
