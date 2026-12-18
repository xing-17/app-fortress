from __future__ import annotations


class IAbstractUtility:
    """
    Abstract utility class for fortress, a namespace of static methods that can not be initialized.

    """

    def __init__(
        self,
        **kwargs,
    ):
        raise TypeError("IAbstractUtility is not intended to be initialized")
