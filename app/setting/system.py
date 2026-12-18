from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from app.internal.abstract.setting import IAbstractSetting
from app.setting._compute import UnionComputeSetting
from app.setting._identity import UnionIdentitySetting
from app.setting._log import LogSetting
from app.setting._vault import UnionVaultSetting


class SystemLogSetting(LogSetting):
    """
    System-level log setting, the root of every other log.

    Attributes:
    ----------
        name (Literal["system"]): fixed as "system"

    """

    name: Literal["system"] = "system"


class SystemSetting(IAbstractSetting):
    """
    Fortress system setting.

    Attributes:
    ----------
        name (str): System name
        node (str): System node name
        log (SystemLogSetting): System log configuration
        identities (list[UnionIdentitySetting]): System identity configurations
        vaults (list[UnionVaultSetting]): The vaults, at least one, each owns its sources and its own paths
        computes (list[UnionComputeSetting]): System compute configurations

    """

    # Plain attributes
    name: str = Field(
        default="fortress",
        description="[Optional] System name",
    )
    node: str = Field(
        default="centre",
        description="[Optional] System node name",
    )

    # Nested attributes
    log: SystemLogSetting = Field(
        default_factory=SystemLogSetting,
        description="[Optional] System log configuration",
    )
    identities: list[UnionIdentitySetting] = Field(
        default_factory=list,
        description="[Optional] System identity configurations",
    )
    vaults: list[UnionVaultSetting] = Field(
        ...,
        min_length=1,
        description="[Required] The vaults, each is an independent root with its sources",
    )
    computes: list[UnionComputeSetting] = Field(
        default_factory=list,
        description="[Optional] System compute configurations",
    )

    @model_validator(mode="after")
    def _check_vault_names(self) -> SystemSetting:
        _vnames: list[str] = [_v.name for _v in self.vaults]
        _dups: list[str] = sorted({_n for _n in _vnames if _vnames.count(_n) > 1})
        if _dups:
            _expr: str = f"{', '.join(_dups)}"
            _msg: str = f"duplicate vault name: {_expr}"
            raise ValueError(_msg)
        return self
