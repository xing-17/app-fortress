from __future__ import annotations

import uuid

from app.internal.abstract.utility import IAbstractUtility


class IID(IAbstractUtility):
    """
    Utility class for generating unique IDs.

    Methods:
    ----------
        generate_id(length: int = 12, prefix: str | None = None) -> str:
            Generate a unique ID with optional length and prefix.

    """

    @staticmethod
    def generate_id(
        length: int = 12,
        prefix: str | None = None,
    ) -> str:
        _id = str(uuid.uuid4())[:length]
        if prefix:
            return f"{prefix}{_id}"
        return _id
