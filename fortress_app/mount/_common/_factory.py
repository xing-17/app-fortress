from __future__ import annotations

from importlib import import_module
from typing import ClassVar

from fortress_app.mount._common._base import BaseMount
from fortress_app.setting import LocationSetting


class MountFactory:
    """
    Mount classes by filesystem, imported on first use so a node only loads the SDK of its vaults.

    Methods:
    ----------
        load(setting: LocationSetting) -> BaseMount:
            The mount of a vault.

    """

    # ---------- Class variables ----------
    _registry: ClassVar[dict[str, str]] = {
        "local": "fortress_app.mount.local.mount:LocalMount",
        "oss": "fortress_app.mount.oss.mount:OSSMount",
        "s3": "fortress_app.mount.s3.mount:S3Mount",
    }

    # ---------- Class methods ----------
    @classmethod
    def load(
        cls,
        setting: LocationSetting,
    ) -> BaseMount:
        _module: str
        _klass: str
        _module, _klass = cls._registry[setting.filesystem].split(":")
        return getattr(import_module(_module), _klass)(setting)
