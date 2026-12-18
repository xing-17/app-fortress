from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from app.internal.constant.geocountry import GeoCountry
from app.internal.constant.sourceboard import SourceBoard
from app.internal.constant.sourceprovider import (
    SourceFetchType,
    SourceProvider,
    SourceProviderType,
)
from app.internal.logstream import LogStream
from app.protocol.storage.storage import Storage
from app.resource._client.web.client import WebClient
from app.resource.source._common._source import BaseSource
from app.resource.source.abs.dataset import ABSDataset
from app.setting._source import ABSSourceSetting


@dataclass(kw_only=True)
class ABSSource(BaseSource):
    """
    ABS (Australian Bureau of Statistics) data source for AU macro statistics

    The ABS SDMX REST API is public, no key is needed.

    URL: https://data.api.abs.gov.au

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.ABS
        type (SourceProviderType):
            Source provider type, fixed to SourceProviderType.GOV
        board (SourceBoard):
            Source board, fixed to SourceBoard.MACRO
        country (GeoCountry):
            Source country, fixed to GeoCountry.AU
        fetch_type (SourceFetchType):
            Source fetch type, fixed to SourceFetchType.AUTOMATIC
        name (str):
            Source name, e.g. "prod_abs"
        description (str):
            Source description, default is "ABS AU macro statistics data source."
        timeout_seconds (float):
            Timeout of a single API request in seconds, default is 60
        log_stream (LogStream | None):
            Source log stream, a stream named after the source is used when omitted
        storage (Storage | None):
            Where the vault of the source is, handed to its datasets, default is None
        owner (str | None):
            Who runs the datasets, the node name, default is the source name

    Methods:
    ----------
        from_setting(setting: ABSSourceSetting) -> ABSSource:
            Build the source from its setting.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.ABS
    type: ClassVar[SourceProviderType] = SourceProviderType.GOV
    board: ClassVar[SourceBoard] = SourceBoard.MACRO
    country: ClassVar[GeoCountry] = GeoCountry.AU
    fetch_type: ClassVar[SourceFetchType] = SourceFetchType.AUTOMATIC

    # Enforced private class variables
    _datasets_module: ClassVar[str] = "app.resource.source.abs.datasets"

    # Enforced public instance variables
    # [Inherited] name: str
    # [Inherited] log_stream: LogStream
    # [Inherited] max_threads: int
    # [Inherited] provision_path: Path | str | None
    description: str = "ABS AU macro statistics data source."
    timeout_seconds: float = 60

    # Private instance variables
    # [Inherited] _dataset_classes: list[type[BaseDataset]] | None
    # [Inherited] _datasets: dict[str, BaseDataset]
    # [Inherited] _lock: threading.RLock
    _client: WebClient = field(
        default_factory=WebClient,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than 0")
        super().__post_init__()

    @classmethod
    def from_setting(
        cls,
        setting: ABSSourceSetting,
        log_stream: LogStream | None = None,
        storage: Storage | None = None,
        owner: str | None = None,
    ) -> ABSSource:
        return cls(
            name=setting.name,
            description=setting.description,
            timeout_seconds=setting.timeout_seconds,
            max_threads=setting.max_threads,
            provision_path=setting.provision_path,
            log_stream=log_stream,
            storage=storage,
            owner=owner,
        )

    def _dataset_kwargs(
        self,
        klass: type[ABSDataset],
    ) -> dict[str, Any]:
        return {
            "client": self._client,
            "timeout_seconds": self.timeout_seconds,
        }
