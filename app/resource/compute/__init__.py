from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from app.resource.compute._common._compute import BaseCompute
from app.resource.compute._common._factory import ComputeFactory
from app.resource.compute._common._run import ComputeRun
from app.resource.compute.pyentrypoint.compute import PyEntrypointCompute

if TYPE_CHECKING:
    from app.resource.compute.fc.compute import FCCompute

# Needs the optional aliyun SDK, so it is resolved on first access.
_LAZY: dict[str, str] = {
    "FCCompute": "app.resource.compute.fc.compute",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        return getattr(import_module(_LAZY[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BaseCompute",
    "ComputeRun",
    "ComputeFactory",
    "PyEntrypointCompute",
    "FCCompute",
]
