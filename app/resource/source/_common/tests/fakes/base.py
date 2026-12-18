from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

import polars as pl

from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.constant.geocountry import GeoCountry
from app.internal.constant.sourceboard import SourceBoard
from app.internal.constant.sourceprovider import SourceFetchType, SourceProvider, SourceProviderType
from app.protocol.constant.constant import WriteMode
from app.resource.source._common._dataset import BaseDataset
from app.resource.source._common._source import BaseSource

_DATASETS_PKG = "app.resource.source._common.tests.fakes"


@dataclass(kw_only=True)
class FakeDataset(BaseDataset):
    provider: ClassVar[SourceProvider] = SourceProvider.TUSHARE
    frequency: ClassVar[FrequencyOption] = FrequencyOption.DAY
    write_mode: ClassVar[WriteMode] = WriteMode.OVERWRITE

    def fetch(self, params: dict[str, Any] | None = None) -> pl.DataFrame:
        return pl.DataFrame({"a": [1, 2, 3]})

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return df.with_columns((pl.col("a") * 2).alias("b"))


@dataclass(kw_only=True)
class FakeSource(BaseSource):
    provider: ClassVar[SourceProvider] = SourceProvider.TUSHARE
    type: ClassVar[SourceProviderType] = SourceProviderType.ORG
    board: ClassVar[SourceBoard] = SourceBoard.FINANCE
    country: ClassVar[GeoCountry] = GeoCountry.CN
    fetch_type: ClassVar[SourceFetchType] = SourceFetchType.AUTOMATIC
    _datasets_module: ClassVar[str] = f"{_DATASETS_PKG}.ok"

    @classmethod
    def from_setting(cls, setting, log_stream=None, storage=None, owner=None) -> FakeSource:
        raise NotImplementedError


@dataclass(kw_only=True)
class FakeAbstractSource(FakeSource):
    _datasets_module: ClassVar[str] = f"{_DATASETS_PKG}.abstract"
