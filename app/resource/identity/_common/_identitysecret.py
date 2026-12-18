from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import ClassVar

from app.internal.abstract.domain import IAbstractDomain
from app.internal.constant.platform import Platform


@dataclass(kw_only=True, frozen=True)
class BaseIdentitySecret(
    IAbstractDomain,
    ABC,
):
    """
    Base class for secrets, a short-lived snapshot produced by an identity for downstream use

    Secret values are declared with `secret_field`, so repr, export and describe never show them.
    Do not use `sha256()` as a fingerprint, the masked export makes different secrets collide.

    Attributes:
    ----------
        platform (Platform):
            Platform type, declared by the subclass

    """

    # Enforced public class variables
    platform: ClassVar[Platform]
