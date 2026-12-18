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
from app.setting._source import RBASourceSetting


@dataclass(kw_only=True)
class RBASource(BaseSource):
    """
    RBA (Reserve Bank of Australia) data source for AU financial data

    Tables are pulled through the third party `rbadata` package, no key is needed.

    URL: https://www.rba.gov.au/statistics/

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.RBA
        type (SourceProviderType):
            Source provider type, fixed to SourceProviderType.GOV
        board (SourceBoard):
            Source board, fixed to SourceBoard.FINANCE
        country (GeoCountry):
            Source country, fixed to GeoCountry.AU
        fetch_type (SourceFetchType):
            Source fetch type, fixed to SourceFetchType.AUTOMATIC
        name (str):
            Source name, e.g. "prod_rba"
        description (str):
            Source description, default is "RBA AU financial data source."
        log_stream (LogStream | None):
            Source log stream, a stream named after the source is used when omitted
        storage (Storage | None):
            Where the vault of the source is, handed to its datasets, default is None
        owner (str | None):
            Who runs the datasets, the node name, default is the source name

    Methods:
    ----------
        from_setting(setting: RBASourceSetting) -> RBASource:
            Build the source from its setting.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.RBA
    type: ClassVar[SourceProviderType] = SourceProviderType.GOV
    board: ClassVar[SourceBoard] = SourceBoard.FINANCE
    country: ClassVar[GeoCountry] = GeoCountry.AU
    fetch_type: ClassVar[SourceFetchType] = SourceFetchType.AUTOMATIC

    # Enforced private class variables
    _datasets_module: ClassVar[str] = "app.resource.source.rba.datasets"

    # Enforced public instance variables
    # [Inherited] name: str
    # [Inherited] log_stream: LogStream
    # [Inherited] max_threads: int
    # [Inherited] provision_path: Path | str | None
    description: str = "RBA AU financial data source."

    # Private instance variables
    # [Inherited] _dataset_classes: list[type[BaseDataset]] | None
    # [Inherited] _datasets: dict[str, BaseDataset]
    # [Inherited] _lock: threading.RLock

    @classmethod
    def from_setting(
        cls,
        setting: RBASourceSetting,
        log_stream: LogStream | None = None,
        storage: Storage | None = None,
        owner: str | None = None,
    ) -> RBASource:
        return cls(
            name=setting.name,
            description=setting.description,
            max_threads=setting.max_threads,
            provision_path=setting.provision_path,
            log_stream=log_stream,
            storage=storage,
            owner=owner,
        )
