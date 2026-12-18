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
from app.resource.source._common._source import BaseSource
from app.resource.source.tushare.dataset import TushareDataset
from app.resource.source.tushare.session import TushareSession
from app.setting._source import TushareSourceSetting


@dataclass(kw_only=True)
class TushareSource(BaseSource):
    """
    Tushare data source for CN trading and financial markets

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.TUSHARE
        type (SourceProviderType):
            Source provider type, fixed to SourceProviderType.ORG
        board (SourceBoard):
            Source board, fixed to SourceBoard.FINANCE
        country (GeoCountry):
            Source country, fixed to GeoCountry.CN
        name (str):
            Source name, e.g. "prod_tushare"
        description (str):
            Source description, default is "Tushare CN trading and financial data source."
        provision_path (str):
            Path for provisioning the source, e.g. "local/provision/source/tushare/"
        log_stream (LogStream | None):
            Source log stream, a stream named after the source is used when omitted
        storage (Storage | None):
            Where the vault of the source is, handed to its datasets, default is None
        owner (str | None):
            Who runs the datasets, the node name, default is the source name
        key (str):
            Tushare API token
        ttl_hours (float):
            Tushare session time-to-live in hours, default is 0.5

    Methods:
    ----------
        from_setting(setting: TushareSourceSetting) -> TushareSource:
            Build the source from its setting.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.TUSHARE
    type: ClassVar[SourceProviderType] = SourceProviderType.ORG
    board: ClassVar[SourceBoard] = SourceBoard.FINANCE
    country: ClassVar[GeoCountry] = GeoCountry.CN
    fetch_type: ClassVar[SourceFetchType] = SourceFetchType.AUTOMATIC

    # Enforced private class variables
    # [Inherited] _provision_path: ClassVar[str]
    _datasets_module: ClassVar[str] = "app.resource.source.tushare.datasets"

    # Enforced public instance variables
    # [Inherited] name: str
    # [Inherited] log_stream: LogStream
    # [Inherited] max_threads: int
    # [Inherited] provision_path: Path | str | None
    key: str = field(repr=False)
    description: str = "Tushare CN trading and financial data source."
    ttl_hours: float = 0.5

    # Private instance variables
    # [Inherited] _dataset_classes: list[type[BaseDataset]] | None
    # [Inherited] _datasets: dict[str, BaseDataset]
    # [Inherited] _lock: threading.RLock
    _session: TushareSession | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("key must not be empty")
        if self.ttl_hours <= 0:
            raise ValueError("ttl_hours must be greater than 0")
        super().__post_init__()
        self._session = TushareSession(
            key=self.key,
            ttl_hours=self.ttl_hours,
        )

    @classmethod
    def from_setting(
        cls,
        setting: TushareSourceSetting,
        log_stream: LogStream | None = None,
        storage: Storage | None = None,
        owner: str | None = None,
    ) -> TushareSource:
        return cls(
            name=setting.name,
            key=setting.key,
            ttl_hours=setting.session_ttl_hours,
            description=setting.description,
            max_threads=setting.max_threads,
            provision_path=setting.provision_path,
            log_stream=log_stream,
            storage=storage,
            owner=owner,
        )

    def _dataset_kwargs(
        self,
        klass: type[TushareDataset],
    ) -> dict[str, Any]:
        return {"session": self._session}
