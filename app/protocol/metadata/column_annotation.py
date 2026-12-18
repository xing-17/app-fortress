from __future__ import annotations

from dataclasses import dataclass

from app.protocol._common.protocol_domain import IProtocolDomain


@dataclass(kw_only=True, frozen=True)
class ColumnAnnotation(IProtocolDomain):
    """
    Static documentation of one dataset column, declared by the dataset class as ColumnAnnotation

    It is not stored with the data and not part of the definition fingerprint,
    so it can change at any time and applies to every partition already written.

    Args:
    ---------
        name (str):
            Name of the column
        description (str):
            What the column means, default is ""
        unit (str):
            Unit of the values, default is ""

    """

    name: str
    description: str = ""
    unit: str = ""
