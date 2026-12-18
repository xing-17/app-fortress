from __future__ import annotations

from dataclasses import dataclass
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
from app.resource.source.nswvg.dataset import NSWVGDataset
from app.setting._source import NSWVGSourceSetting


@dataclass(kw_only=True)
class NSWVGSource(BaseSource):
    """
    NSW Valuer General data source for AU property sales information (PSI)

    The files are downloaded manually and dropped into the provision path,
    one sub-directory per dataset.

    URL: https://valuation.property.nsw.gov.au/embed/propertySalesInformation

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.NSWVG
        type (SourceProviderType):
            Source provider type, fixed to SourceProviderType.ORG
        board (SourceBoard):
            Source board, fixed to SourceBoard.HOUSING
        country (GeoCountry):
            Source country, fixed to GeoCountry.AU
        fetch_type (SourceFetchType):
            Source fetch type, fixed to SourceFetchType.PROVISION
        name (str):
            Source name, e.g. "prod_nswvg"
        description (str):
            Source description, default is "NSW Valuer General data source for properties."
        provision_path (Path | str | None):
            Path holding the manually downloaded files, e.g. "local/provision/source/nswvg/"
        log_stream (LogStream | None):
            Source log stream, a stream named after the source is used when omitted
        storage (Storage | None):
            Where the vault of the source is, handed to its datasets, default is None
        owner (str | None):
            Who runs the datasets, the node name, default is the source name

    Methods:
    ----------
        from_setting(setting: NSWVGSourceSetting) -> NSWVGSource:
            Build the source from its setting.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.NSWVG
    type: ClassVar[SourceProviderType] = SourceProviderType.ORG
    board: ClassVar[SourceBoard] = SourceBoard.HOUSING
    country: ClassVar[GeoCountry] = GeoCountry.AU
    fetch_type: ClassVar[SourceFetchType] = SourceFetchType.PROVISION

    # Enforced private class variables
    _datasets_module: ClassVar[str] = "app.resource.source.nswvg.datasets"

    # Enforced public instance variables
    # [Inherited] name: str
    # [Inherited] log_stream: LogStream
    # [Inherited] max_threads: int
    # [Inherited] provision_path: Path | str | None
    description: str = "NSW Valuer General data source for properties. More information: https://valuation.property.nsw.gov.au/embed/propertySalesInformation"

    # Private instance variables
    # [Inherited] _dataset_classes: list[type[BaseDataset]] | None
    # [Inherited] _datasets: dict[str, BaseDataset]
    # [Inherited] _lock: threading.RLock

    @classmethod
    def from_setting(
        cls,
        setting: NSWVGSourceSetting,
        log_stream: LogStream | None = None,
        storage: Storage | None = None,
        owner: str | None = None,
    ) -> NSWVGSource:
        return cls(
            name=setting.name,
            provision_path=setting.provision_path,
            description=setting.description,
            max_threads=setting.max_threads,
            log_stream=log_stream,
            storage=storage,
            owner=owner,
        )

    def _dataset_kwargs(
        self,
        klass: type[NSWVGDataset],
    ) -> dict[str, Any]:
        return {"provision_path": self.provision_path / klass.name}
