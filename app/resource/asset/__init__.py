from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from ._common._asset import BaseAsset
from ._common._assetfile import BaseAssetfile
from ._common._factory import VaultFactory
from ._common._mount import DRAMount
from ._common._vault import BaseVault
from .local.asset import LocalAsset
from .local.assetfile import LocalAssetfile
from .local.vault import LocalVault

if TYPE_CHECKING:
    from .oss.asset import OSSAsset
    from .oss.assetfile import OSSAssetfile
    from .oss.vault import OSSVault

# Need the optional aliyun SDK, so they are resolved on first access.
_LAZY: dict[str, str] = {
    "OSSAsset": ".oss",
    "OSSAssetfile": ".oss",
    "OSSVault": ".oss",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        return getattr(import_module(_LAZY[name], __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "DRAMount",
    "VaultFactory",
    "BaseVault",
    "BaseAsset",
    "BaseAssetfile",
    "OSSVault",
    "OSSAsset",
    "LocalVault",
    "LocalAsset",
    "LocalAssetfile",
    "OSSAssetfile",
]
