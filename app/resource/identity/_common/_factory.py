from __future__ import annotations

from importlib import import_module
from types import ModuleType

from app.internal.constant.platform import Platform
from app.resource.identity._common._identity import BaseIdentity
from app.setting._identity import UnionIdentitySetting


class IdentityFactory:
    """
    Factory class for identity instances based instances by platform type.

    Attributes:
    ----------
        _registry (dict[Platform, str]):
            A mapping of platform names to their corresponding module and class paths.

    Example:
    ----------
        >>> klass = IdentityFactory.get(Platform.ALIYUN)
        >>> instance = klass(
        ...     name="my_identity",
        ...     platform=Platform.ALIYUN,
        ... )

    """

    # Registry mapping platform name to corresponding module and class paths.
    _registry: dict[Platform, str] = {
        Platform.ALIYUN: "app.resource.identity.aliyun.identity:AliyunIdentity",
        Platform.AWS: "app.resource.identity.aws.identity:AWSIdentity",
        Platform.LOCAL: "app.resource.identity.local.identity:LocalIdentity",
    }

    @classmethod
    def get(
        cls,
        platform: Platform | str,
    ) -> type[BaseIdentity] | None:
        _target: str | None = cls._registry.get(platform, None)
        if not _target:
            raise ValueError(f"'{platform}' identity not found.")

        # Dynamically import the module and callable class
        _module_path, _klass_name = _target.split(":")
        _module: ModuleType = import_module(_module_path)
        _klass: type[BaseIdentity] = getattr(_module, _klass_name)

        # Ensure imported class is a subclass of BaseIdentity
        if not isinstance(_klass, type):
            _msg: str = f"Expecting class, got {_klass!r}."
            raise TypeError(_msg)
        if not issubclass(_klass, BaseIdentity):
            _msg: str = f"Expecting subclass of BaseIdentity, got {_klass!r}."
            raise TypeError(_msg)
        return _klass

    @classmethod
    def load(
        cls,
        setting: UnionIdentitySetting,
    ) -> BaseIdentity:
        klass: type[BaseIdentity] | None = cls.get(setting.platform)
        return klass.from_setting(setting)
