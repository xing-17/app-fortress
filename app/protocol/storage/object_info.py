from __future__ import annotations

from dataclasses import dataclass

from app.protocol._common.protocol_domain import IProtocolDomain


@dataclass(kw_only=True, frozen=True)
class ObjectInfo(IProtocolDomain):
    """
    One object a storage lists.

    Args:
    ----------
        location (str):
            Location relative to the vault root, "/" separated.
        bytes (int):
            Size of the object.

    """

    location: str
    bytes: int
