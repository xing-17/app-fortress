from __future__ import annotations

from dataclasses import dataclass

from app.protocol._common.protocol_domain import IProtocolDomain


@dataclass(kw_only=True, frozen=True)
class ColumnDefinition(IProtocolDomain):
    """
    One column of a dataset as consumers see it.

    Args:
    ----------
        name (str):
            Name of the column.
        dtype (str):
            Data type of the column, a partition column is a string because its value comes from the location.
        description (str):
            What the column means, default is "".
        unit (str):
            Unit of the values, default is "".

    """

    name: str
    dtype: str
    description: str = ""
    unit: str = ""
