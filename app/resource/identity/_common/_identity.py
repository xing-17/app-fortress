from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

from app.internal.abstract.domain import IAbstractDomain
from app.internal.constant.platform import Platform
from app.resource.identity._common._identitysecret import BaseIdentitySecret
from app.setting._identity import UnionIdentitySetting


@dataclass(kw_only=True)
class BaseIdentity(
    IAbstractDomain,
    ABC,
):
    """
    Base class for identity resources

    Args:
    ----------
        name (str): Identity name

    Methods:
    ----------
        from_setting(setting: UnionIdentitySetting) -> BaseIdentity:
            Create an identity from its setting.
        default() -> BaseIdentity:
            An identity on the default credential chain of the platform.
        as_secret() -> BaseIdentitySecret:
            Produce a fresh secret on every call, it may reach the network and must not be cached.

    """

    # Enforced public class variables
    platform: ClassVar[Platform]

    # Enforced instance variables
    name: str

    @classmethod
    @abstractmethod
    def from_setting(
        cls,
        setting: UnionIdentitySetting,
    ) -> BaseIdentity: ...

    @classmethod
    @abstractmethod
    def default(cls) -> BaseIdentity: ...

    @abstractmethod
    def as_secret(self) -> BaseIdentitySecret: ...
