from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable, ClassVar

import polars as pl

from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.constant.sourceprovider import SourceProvider
from app.internal.util.clock import IClock
from app.protocol.constant.constant import WriteMode
from app.resource.accessory.coolant.coolant import Coolant
from app.resource.accessory.jitter.jitter import Jitter
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.accessory.retry.retry import Retry
from app.resource.source._common._dataset import BaseDataset
from app.resource.source.tushare.session import TushareSession


@dataclass(kw_only=True)
class TushareDataset(BaseDataset):
    """
    Base class for Tushare datasets, constructed via `TushareSource.dataset()`

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.TUSHARE
        name (str):
            Dataset name, declared by the subclass
        partitions (list[str]):
            Partition keys of the dataset, default is []
        frequency (FrequencyOption):
            Update frequency, default is FrequencyOption.DAY
        timezone (str):
            Time zone of every date the dataset takes or stamps (params, delta window, snapshotdate),
            fixed to "Asia/Shanghai" as Tushare dates are China dates
        write_mode (WriteMode):
            Default is WriteMode.OVERWRITE, a run of the same day replaces the snapshot
        description (str):
            Dataset description, default is ""
        method (str):
            Tushare API method name, declared by the subclass
        paginate (Paginate):
            Pagination configuration, declared by the subclass
        jitter (Jitter):
            Random sleep between pages, default is 0 ~ 0.2 seconds
        coolant (Coolant):
            Fixed sleep between pages, default is 0 seconds
        retry (Retry):
            Retry policy of a single page request, default is 3 retries
        session (TushareSession):
            Tushare session for API calls
        log_stream (LogStream):
            Log stream shared by the source

    Methods:
    ----------
        call(method: str, params: dict) -> pl.DataFrame:
            Call a Tushare API method page by page with retry, and concatenate the pages.
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch raw data by calling the declared `method`, every param named `*_date` is given as
            `YYYY-MM-DD` or `YYYYMMDD` and sent to Tushare as `YYYYMMDD`.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Transform the fetched data, declared by the subclass.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.TUSHARE
    write_mode: ClassVar[WriteMode] = WriteMode.OVERWRITE
    frequency: ClassVar[FrequencyOption] = FrequencyOption.DAY
    timezone: ClassVar[str] = "Asia/Shanghai"
    # [Inherited] name: ClassVar[str] = ?
    # [Inherited] partitions: ClassVar[str] = ?
    # [Inherited] description: ClassVar[str] = ""
    method: ClassVar[str]
    paginate: ClassVar[Paginate]  # NO default pagination configuration
    jitter: ClassVar[Jitter] = Jitter(  # Default jitter configuration
        min_seconds=0,
        max_seconds=0.2,
    )
    coolant: ClassVar[Coolant] = Coolant(  # Default coolant configuration
        interval=0,
    )
    retry: ClassVar[Retry] = Retry(  # Default retry configuration
        max_retries=3,
        interval=30,
        backoff_rate=1.0,
    )

    # Enforced instance variables
    # [Inherited] log_stream: LogStream
    session: TushareSession

    def _check_session(self) -> bool:
        if not self.session:
            return False
        if not self.session.api:
            return False
        return True

    def _fetch_page(
        self,
        callable: Callable,
        params: dict,
        retry: Retry,
    ) -> pl.DataFrame:
        for _attempt in retry.attempts():
            with _attempt:
                return pl.from_pandas(callable(**params))
        _msg: str = f"Tushare page fetch failed, params={params}"
        raise RuntimeError(_msg)

    def call(
        self,
        method: str,
        params: dict,
    ) -> pl.DataFrame:
        # Ensure that the session is available
        if not self._check_session():
            _msg: str = "Tushare session is not ready."
            self.log_stream.error(_msg)
            raise ValueError(_msg)

        # Secure API method access
        _callable = getattr(self.session.api, method, None)
        if not _callable or not callable(_callable):
            _msg: str = f"Tushare API method '{method}' not found."
            self.log_stream.error(_msg)
            raise ValueError(_msg)

        # Paginate through the API results
        _paginate: Paginate = self.paginate.clone()
        _retry: Retry = self.retry.clone()
        _frames: list[pl.DataFrame] = []
        for _page in _paginate.pages():
            _params = params.copy() if params else {}
            _params["limit"] = _page.size
            _params["offset"] = _page.offset
            _frame = self._fetch_page(_callable, _params, _retry)
            if _frame.is_empty():
                break
            _frames.append(_frame)
            self.log_stream.debug(f"Invoke '{method}' page={_page.number} row={_frame.height} OK")

            # Last page must < size
            if _frame.height < _page.size:
                break
            if self.coolant:
                self.coolant.run()
            if self.jitter:
                self.jitter.run()

        if _frames:
            return pl.concat(
                _frames,
                how="vertical_relaxed",
                rechunk=False,
            )
        else:
            return pl.DataFrame()

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        return self.call(
            method=self.method,
            params={_k: self._param_value(_k, _v) for _k, _v in (params or {}).items()},
        )

    # Tushare takes YYYYMMDD only
    def _param_value(
        self,
        key: str,
        value: object,
    ) -> object:
        if not key.endswith("_date") or value is None:
            return value
        try:
            return IClock.from_iso(str(value), self.timezone).strftime("%Y%m%d")
        except ValueError as e:
            _msg: str = f"Param '{key}' must be YYYY-MM-DD or YYYYMMDD, got {value!r}"
            raise ValueError(_msg) from e

    @abstractmethod
    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame: ...

    # ---------- Column manipulation helpers ----------

    def _col_add_snapshotdate(
        self,
        frame: pl.DataFrame,
    ) -> pl.DataFrame:
        # A column-less empty frame would otherwise broadcast the literal into one bogus row
        if frame.is_empty():
            return frame
        _snapshotdate: str = IClock.current_snapshotdate(self.timezone)
        return frame.with_columns(pl.lit(_snapshotdate).alias("snapshotdate"))

    # The fact date (China time), not the run day, so a backfill or a late row lands in its own day
    def _col_add_date(
        self,
        frame: pl.DataFrame,
        column: str = "trade_date",
    ) -> pl.DataFrame:
        if frame.is_empty():
            return frame
        return frame.with_columns(pl.col(column).dt.strftime("%Y-%m-%d").alias("date"))

    # An all-empty column arrives as Null, which has no string methods
    def _col_format_date_value(
        self,
        df: pl.DataFrame,
        cols: list[str],
    ) -> pl.DataFrame:
        for col in cols:
            if col in df.columns:
                df = df.with_columns(pl.col(col).cast(pl.String).str.strptime(pl.Date, format="%Y%m%d"))
        return df

    def _col_ensure_float_columns(
        self,
        df: pl.DataFrame,
        cols: list[str],
    ) -> pl.DataFrame:
        for col in cols:
            if col in df.columns:
                df = df.with_columns(pl.col(col).cast(pl.Float64))
        return df

    def _col_ensure_bool_columns(
        self,
        df: pl.DataFrame,
        cols: list[str],
    ) -> pl.DataFrame:
        for col in cols:
            if col in df.columns:
                df = df.with_columns(pl.col(col).cast(pl.Boolean))
        return df

    # Tushare writes "-" for a value that does not apply, a float cast would fail on it
    def _col_dash_to_null(
        self,
        df: pl.DataFrame,
        cols: list[str],
    ) -> pl.DataFrame:
        for col in cols:
            if col in df.columns:
                _text = pl.col(col).cast(pl.String)
                df = df.with_columns(pl.when(_text.str.strip_chars() == "-").then(None).otherwise(_text).alias(col))
        return df


class TushareDeltaDataset(TushareDataset):
    """
    Base class for Tushare delta-load datasets, partitioned by date

    A delta dataset is run every natural day, weekends included, and fetches whatever is available.
    `date` is the `trade_date` (the as-of day in China time), not the run day, so every row sits in the
    partition of the day it describes however late it is fetched, and a rerun or a backfill of a trade
    date overwrites that date's partition. A run may therefore write several partitions, or none.
    A dataset with no `trade_date` takes its own fact date (a Shibor `date`, a dividend `ann_date`).
    Datasets that reload the whole table every run are the full-load ones, they extend
    `TushareDataset` directly. `transform` of a delta dataset must parse that date column first.

    Args:
    ----------
        origin (list[str]):
            Columns of the Tushare API response, declared by the subclass
        lookback_days (int):
            Days before today a default run starts from, default is 1

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            `params` go to Tushare as given. Without `start_date`, `end_date` and `trade_date` the window
            is `today - lookback_days` .. `today` (both ends included), and `fields` defaults
            to every column of `origin`, Tushare leaves some columns out otherwise.

    """

    origin: ClassVar[list[str]]
    lookback_days: ClassVar[int] = 1

    def _default_params(
        self,
        params: dict | None = None,
    ) -> dict:
        _params: dict = dict(params or {})
        # An unfiltered call returns the latest rows,
        # which cut the newest date short
        if not any(_k in _params for _k in ("start_date", "end_date", "trade_date")):
            _today = IClock.current(self.timezone)
            _params["start_date"] = (_today - timedelta(days=self.lookback_days)).strftime("%Y%m%d")
            _params["end_date"] = _today.strftime("%Y%m%d")
        _params.setdefault("fields", ",".join(self.origin))
        return _params

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        return super().fetch(self._default_params(params))
