from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from app.internal.constant.geocountry import GeoCountry
from app.internal.constant.sourceboard import SourceBoard
from app.internal.constant.sourceprovider import (
    SourceFetchType,
    SourceProvider,
    SourceProviderType,
)
from app.internal.logstream import LogStream
from app.protocol.storage.storage import Storage
from app.resource.source._common._source import BaseSource
from app.setting._source import AkshareSourceSetting


@dataclass(kw_only=True)
class AkshareSource(BaseSource):
    """
    AKShare data source for CN macro snapshots.

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.AKSHARE
        type (SourceProviderType):
            Source provider type, fixed to SourceProviderType.ORG
        board (SourceBoard):
            Source board, fixed to SourceBoard.MACRO
        country (GeoCountry):
            Source country, fixed to GeoCountry.CN
        fetch_type (SourceFetchType):
            Source fetch type, fixed to SourceFetchType.AUTOMATIC
        name (str):
            Source name, e.g. "prod_akshare"
        description (str):
            Source description, default is "AKShare China macroeconomic snapshots."
        max_threads (int):
            Max threads running the datasets
        provision_path (Path | str | None):
            Provision path of the source
        log_stream (LogStream | None):
            Source log stream, a stream named after the source is used when omitted
        storage (Storage | None):
            Where the vault of the source is, handed to its datasets, default is None
        owner (str | None):
            Who runs the datasets, the node name, default is the source name

    Methods:
    ----------
        from_setting(setting: AkshareSourceSetting) -> AkshareSource:
            Build the source from its setting.

    """

    provider: ClassVar[SourceProvider] = SourceProvider.AKSHARE
    type: ClassVar[SourceProviderType] = SourceProviderType.ORG
    board: ClassVar[SourceBoard] = SourceBoard.MACRO
    country: ClassVar[GeoCountry] = GeoCountry.CN
    fetch_type: ClassVar[SourceFetchType] = SourceFetchType.AUTOMATIC

    # Enforced private class variables
    _datasets_module: ClassVar[str] = "app.resource.source.akshare.datasets"

    # Enforced public instance variables
    # [Inherited] name: str
    # [Inherited] log_stream: LogStream
    # [Inherited] max_threads: int
    # [Inherited] provision_path: Path | str | None
    description: str = "AKShare China macroeconomic snapshots."

    # Private instance variables
    # [Inherited] _dataset_classes: list[type[BaseDataset]] | None
    # [Inherited] _datasets: dict[str, BaseDataset]
    # [Inherited] _lock: threading.RLock

    @classmethod
    def from_setting(
        cls,
        setting: AkshareSourceSetting,
        log_stream: LogStream | None = None,
        storage: Storage | None = None,
        owner: str | None = None,
    ) -> AkshareSource:
        return cls(
            name=setting.name,
            description=setting.description,
            max_threads=setting.max_threads,
            provision_path=setting.provision_path,
            log_stream=log_stream,
            storage=storage,
            owner=owner,
        )
