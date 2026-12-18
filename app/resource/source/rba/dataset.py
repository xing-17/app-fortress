from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, ClassVar

import polars as pl

from app.internal.constant.sourceprovider import SourceProvider
from app.internal.util.clock import IClock
from app.protocol.constant.constant import WriteMode
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.retry.retry import Retry
from app.resource.source._common._dataset import BaseDataset


@dataclass(kw_only=True)
class RBADataset(BaseDataset):
    """
    Base class for RBA datasets, constructed via `RBASource.dataset()`

    Every run pulls the whole statistical table through the `rbadata` package
    and stores it as one `snapshotdate` partition (dated in UTC),
    revisions are left to downstream models.

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.RBA
        name (str):
            Dataset name, declared by the subclass
        partitions (list[str]):
            Partition keys of the dataset, declared by the subclass
        frequency (FrequencyOption):
            Update frequency, declared by the subclass
        write_mode (WriteMode):
            Fixed to WriteMode.OVERWRITE, a run of the same day replaces the snapshot
        description (str):
            Dataset description, default is ""
        table_no (str):
            RBA statistical table number, e.g. "f1.1", declared by the subclass
        retry (Retry):
            Retry policy of the request, default is 3 retries with exponential backoff
        log_stream (LogStream):
            Log stream shared by the source

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch the whole table, `params` is ignored as the table is always pulled in full.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Add `snapshotdate`, subclasses may extend it.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.RBA
    write_mode: ClassVar[WriteMode] = WriteMode.OVERWRITE
    # [Inherited] name: ClassVar[str] = ?
    # [Inherited] partitions: ClassVar[list[str]] = ?
    # [Inherited] frequency: ClassVar[FrequencyOption] = ?
    # [Inherited] description: ClassVar[str] = ""
    table_no: ClassVar[str]
    retry: ClassVar[Retry] = Retry(
        max_retries=3,
        interval=5,
        backoff_rate=2.0,
    )
    # Every RBA table is a long-format frame with the same columns
    # so the descriptions are shared
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="date",
            description="Observation date of the value, the last day of the month or quarter for monthly and quarterly tables.",
        ),
        ColumnAnnotation(
            name="description",
            description="Series description from the RBA table header, with the measure and its qualifiers separated by semicolons.",
        ),
        ColumnAnnotation(
            name="frequency",
            description="Frequency label from the RBA table header. It is blank for most tables, use the dataset frequency instead.",
        ),
        ColumnAnnotation(
            name="series_id",
            description="RBA series identifier, unique within a table, e.g. GCPIAG.",
        ),
        ColumnAnnotation(
            name="series_type",
            description="Series treatment from the RBA table header, e.g. Original, Seasonally adjusted or Indicative.",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="Date the table was pulled, in UTC. It is the partition key, not an RBA field.",
        ),
        ColumnAnnotation(
            name="source",
            description="Download channel used by the rbadata package, normally csv. It is not an RBA publisher field.",
        ),
        ColumnAnnotation(
            name="table",
            description="RBA statistical table number in upper case, e.g. F1.1.",
        ),
        ColumnAnnotation(
            name="units",
            description="Unit of the value of this series, e.g. Per cent, $ million, an index base or a currency code.",
        ),
        ColumnAnnotation(
            name="value",
            description="Observed value of the series on the date, expressed in the units column. Missing observations are dropped.",
        ),
    ]

    # Enforced instance variables
    # [Inherited] log_stream: LogStream

    def _request(self) -> pl.DataFrame:
        try:
            import rbadata
        except ImportError as e:
            _msg: str = "rbadata is not installed; run: pip install 'app-fortress[rba]'"
            raise RuntimeError(_msg) from e

        # rbadata parses dd/mm/YYYY without dayfirst
        # month-end dates are unambiguous so the result is right
        warnings.filterwarnings(
            "ignore",
            message="Parsing dates in .* format when dayfirst=False",
            category=UserWarning,
        )
        # use_cache=False, the local cache of rbadata would make a run return stale data
        _pdf = rbadata.read_rba(
            table_no=self.table_no,
            use_cache=False,
        )
        return pl.from_pandas(_pdf)

    def _fetch(self) -> pl.DataFrame:
        _retry: Retry = self.retry.clone(logstream=self.log_stream)
        for _attempt in _retry.attempts():
            with _attempt:
                return self._request()
        _msg: str = f"RBA request failed after table_no={self.table_no}"
        raise RuntimeError(_msg)

    def fetch(
        self,
        params: dict[str, Any] | None = None,
    ) -> pl.DataFrame:
        if params:
            _msg: str = f"RBA table '{self.table_no}' is always pulled in full, params={params} ignored"
            self.log_stream.warning(_msg)
        _df: pl.DataFrame = self._fetch()
        if _df.is_empty():
            _msg: str = f"RBA table '{self.table_no}' returned no records"
            self.log_stream.warning(_msg)
        else:
            _msg: str = f"Fetch '{self.table_no}' row={_df.height} OK"
            self.log_stream.debug(_msg)
        return _df

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        if df.is_empty():
            return df
        return self._col_add_snapshotdate(df)

    def _col_add_snapshotdate(
        self,
        frame: pl.DataFrame,
    ) -> pl.DataFrame:
        _snapshotdate: str = IClock.current_snapshotdate()
        return frame.with_columns(pl.lit(_snapshotdate).alias("snapshotdate"))
