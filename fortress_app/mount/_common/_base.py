from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from fortress_region.identity import BaseIdentity
from fortress_region.protocol import AssetLayout, Kind, Tier

from fortress_app.mount._common._model import DRAMount, DRASecret
from fortress_app.setting import LocationSetting


class BaseMount(ABC):
    """
    How the query engine reaches one vault, one subclass per filesystem.

    Args:
    ----------
        setting (LocationSetting):
            The vault.

    Attributes:
    ----------
        filesystem (str):
            Filesystem of the vaults the class serves.
        root (str):
            URI of the vault root, ends with "/".

    Methods:
    ----------
        identity() -> BaseIdentity | None:
            Who reads the vault, the identity of the setting or the credential chain.
        secret() -> DRASecret | None:
            Current credentials of the vault, may reach the network, None when none are needed.
        directory(source: str, dataset: str) -> str:
            Folder of the compact files of a dataset.
        mount(vault: str, source: str, dataset: str, locations: list[str]) -> DRAMount:
            The dataset as exactly these files, locations relative to the vault root.

    """

    # ---------- Class variables ----------
    filesystem: ClassVar[str]

    # ---------- Instance variables ----------
    setting: LocationSetting
    root: str

    def __init__(
        self,
        setting: LocationSetting,
    ) -> None:
        self.setting = setting
        self.root = self._build_root()

    # ---------- Public methods ----------
    @abstractmethod
    def identity(self) -> BaseIdentity | None:
        """Who reads the vault."""

    def secret(self) -> DRASecret | None:
        return None

    def directory(
        self,
        source: str,
        dataset: str,
    ) -> str:
        _layout: AssetLayout = AssetLayout(
            source=source,
            dataset=dataset,
            tier=Tier.COMPACT,
        )
        return f"{self.root}{_layout.kind_path(Kind.PARTITIONS)}/"

    def mount(
        self,
        vault: str,
        source: str,
        dataset: str,
        locations: list[str],
    ) -> DRAMount:
        return DRAMount(
            name=f"{vault}.{source}.{dataset}",
            directory=self.directory(source, dataset),
            files=tuple(f"{self.root}{_l}" for _l in locations),
        )

    # ---------- Private methods ----------
    @abstractmethod
    def _build_root(self) -> str:
        """URI of the vault root."""

    def _join(
        self,
        base: str,
    ) -> str:
        _prefix: str = self.setting.prefix.strip("/")
        return f"{base}/{_prefix}/" if _prefix else f"{base}/"
