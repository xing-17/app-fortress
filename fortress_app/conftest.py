from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, ClassVar

import polars as pl
import pytest
from fortress_region import Fortress
from fortress_region.internal.constant.frequencyoption import FrequencyOption
from fortress_region.internal.constant.sourceprovider import SourceProvider
from fortress_region.internal.logstream import LogStream
from fortress_region.protocol import Run, WriteMode
from fortress_region.source import BaseDataset


@dataclass(kw_only=True)
class SampleDataset(BaseDataset):
    """A daily dataset written by the real engine, `rows` is what the next run fetches."""

    provider: ClassVar[SourceProvider] = SourceProvider.TUSHARE
    name: ClassVar[str] = "sample_daily"
    partitions: ClassVar[list[str]] = ["date"]
    frequency: ClassVar[FrequencyOption] = FrequencyOption.DAY
    write_mode: ClassVar[WriteMode] = WriteMode.OVERWRITE
    rows: ClassVar[dict[str, list]] = {"date": ["2026-01-01", "2026-01-02"], "v": [1, 2]}

    def fetch(
        self,
        params: dict[str, Any] | None = None,
    ) -> pl.DataFrame:
        if params and params.get("fail"):
            raise RuntimeError("token expired")
        return pl.DataFrame((params or {}).get("rows") or self.rows)

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        return df


class OtherDataset(SampleDataset):
    name: ClassVar[str] = "other_daily"


class VaultKit:
    """Write datasets of a `demo` source into a vault the way the engine does."""

    def __init__(
        self,
        fortress: Fortress,
        owner: str = "fn-demo",
    ) -> None:
        self.fortress = fortress
        self.owner = owner
        self._clock: datetime = datetime.now(timezone.utc) - timedelta(seconds=30)

    def dataset(
        self,
        klass: type[SampleDataset] = SampleDataset,
    ) -> SampleDataset:
        return klass(
            log_stream=LogStream(name="demo"),
            storage=self.fortress.storage,
            source="demo",
            owner=self.owner,
        )

    def write(
        self,
        klass: type[SampleDataset] = SampleDataset,
        rows: dict[str, list] | None = None,
        compact: bool = True,
    ) -> str:
        _dataset: SampleDataset = self.dataset(klass)
        _run_id: str = _dataset.run(
            params={"rows": rows},
            run=self._next_run(),
        ).run_id
        if compact:
            _dataset.asset_compact().compact(
                run=self._next_run(),
                grace=timedelta(0),
            )
        return _run_id

    # Run ids are to the second, so successive runs are spaced apart as real ones are
    def _next_run(self) -> Run:
        self._clock += timedelta(seconds=1)
        return Run.new(now=self._clock)


@pytest.fixture
def vault_root(
    tmp_path: Path,
) -> Path:
    return tmp_path / "vault"


@pytest.fixture
def kit(
    vault_root: Path,
) -> VaultKit:
    return VaultKit(Fortress(filesystem="local", bucket=str(vault_root)))
