from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from app.resource.identity._common._factory import IdentityFactory
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity._common._identitysecret import BaseIdentitySecret
from app.resource.identity.local.identity import LocalIdentity
from app.resource.identity.local.identitysecret import LocalIdentitySecret

if TYPE_CHECKING:
    from app.resource.identity.aliyun.identity import AliyunIdentity
    from app.resource.identity.aliyun.identitysecret import AliyunIdentitySecret

# Need the optional aliyun SDK, so they are resolved on first access.
_LAZY: dict[str, str] = {
    "AliyunIdentity": "app.resource.identity.aliyun.identity",
    "AliyunIdentitySecret": "app.resource.identity.aliyun.identitysecret",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        return getattr(import_module(_LAZY[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "LocalIdentity",
    "AliyunIdentity",
    "BaseIdentity",
    "IdentityFactory",
    "BaseIdentitySecret",
    "LocalIdentitySecret",
    "AliyunIdentitySecret",
]
