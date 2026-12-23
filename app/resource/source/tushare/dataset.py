from __future__ import annotations

import threading
import time
from abc import abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, ClassVar

import polars as pl

from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.constant.sourceprovider import SourceProvider
from app.internal.util.clock import IClock
from app.protocol.constant.constant import WriteMode
from app.protocol.run.run import Run
from app.protocol.run.run_record import RunRecord
from app.resource.accessory.coolant.coolant import Coolant
from app.resource.accessory.jitter.jitter import Jitter
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.accessory.retry.retry import Retry
from app.resource.source._common._dataset import BaseDataset
from app.resource.source.tushare.ratelimiter import RateLimiter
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
        rate_per_minute (int | None):
            Calls a minute of the whole dataset, default is None, no limit. When set, every API call of a run
            (every page, every thread) waits for its slot, and `coolant` and `jitter` are not used
        max_workers (int):
            Threads of `TushareDeltaDataset._fetch_each`, default is 1, serial
        session (TushareSession):
            Tushare session for API calls
        log_stream (LogStream):
            Log stream shared by the source

    Methods:
    ----------
        run(params: dict | None = None, run: Run | None = None) -> RunRecord:
            Run the dataset, and log the params, the start and end time, the seconds and the outcome of it.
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
    rate_per_minute: ClassVar[int | None] = None
    max_workers: ClassVar[int] = 1

    # Enforced instance variables
    # [Inherited] log_stream: LogStream
    session: TushareSession
    _limiter: RateLimiter | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    _limiter_lock: threading.Lock = field(
        default_factory=threading.Lock,
        init=False,
        repr=False,
        compare=False,
    )

    def run(
        self,
        params: dict[str, Any] | None = None,
        run: Run | None = None,
    ) -> RunRecord:
        _began: datetime = IClock.current(self.timezone)
        _started: float = time.perf_counter()
        self.log_stream.info(f"Tushare {self.name} run start at {_began.isoformat()} params={params}")
        self.log_stream.info(f"Tushare {self.name} run params={params}")
        try:
            _record: RunRecord = super().run(params, run)
        except Exception as e:
            _seconds: float = time.perf_counter() - _started
            self.log_stream.error(
                f"Tushare {self.name} run FAILED params={params} start={_began.isoformat()} "
                f"end={IClock.current(self.timezone).isoformat()} seconds={_seconds:.2f} {type(e).__name__}: {e}"
            )
            raise

        _seconds = time.perf_counter() - _started
        _end: datetime = IClock.current(self.timezone)
        self.log_stream.info(f"Tushare {self.name} run OK")
        self.log_stream.info(f"Tushare {self.name} start={_began.isoformat()} end={_end.isoformat()}")
        self.log_stream.info(f"Tushare {self.name} files={_record.file_count} rows={_record.row_count}")
        return _record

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
                _limiter: RateLimiter | None = self._get_limiter()
                if _limiter:
                    _limiter.acquire()
                return pl.from_pandas(callable(**params))
        _msg: str = f"Tushare page fetch failed, params={params}"
        raise RuntimeError(_msg)

    # One limiter per dataset instance, shared by every thread of its run
    def _get_limiter(self) -> RateLimiter | None:
        if not self.rate_per_minute:
            return None
        with self._limiter_lock:
            if self._limiter is None:
                self._limiter = RateLimiter(self.rate_per_minute)
            return self._limiter

    # The limiter replaces the fixed and random sleeps
    def _pause(self) -> None:
        if self.rate_per_minute:
            return
        if self.coolant:
            self.coolant.run()
        if self.jitter:
            self.jitter.run()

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
            self._pause()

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

    Tushare refuses an offset above 100000 and a window of many days easily passes it, so the dataset is
    fetched one day per call, a window is a loop over its days. A day that is not a trade date returns nothing.
    A dataset whose single day is still too big lists its codes with `code_list` and fetches one code per call.

    Args:
    ----------
        origin (list[str]):
            Columns of the Tushare API response, declared by the subclass
        date_param (str):
            Name of the API param that takes one day, default is "trade_date"
        lookback_days (int):
            Days before today a default run starts from, default is 0, today only
        code_list (tuple[str, dict] | None):
            API method and params that list the codes, default is None. When set, `fetch` calls the
            dataset method once per code with the whole window, so keep the window short
        trading_days_only (bool):
            Default is False. When True, a code-by-code fetch asks the SSE calendar once first, returns nothing
            if the window has no trading day, and narrows the window to its first and last trading day.
            Do not set it for a date that is not a trading day by nature, such as an announcement date

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Without `start_date`, `end_date` and the day param the window is `today - lookback_days` .. `today`
            (China time, both ends included), `fields` defaults to every column of `origin`, Tushare leaves some
            columns out otherwise. Other params go to every call as given. A given day param is one call.

    """

    origin: ClassVar[list[str]]
    date_param: ClassVar[str] = "trade_date"
    lookback_days: ClassVar[int] = 0
    code_list: ClassVar[tuple[str, dict[str, str]] | None] = None
    trading_days_only: ClassVar[bool] = False

    def _to_day(
        self,
        key: str,
        value: object,
    ) -> str:
        try:
            return IClock.from_iso(str(value), self.timezone).strftime("%Y%m%d")
        except ValueError as e:
            _msg: str = f"Param '{key}' must be YYYY-MM-DD or YYYYMMDD, got {value!r}"
            raise ValueError(_msg) from e

    def _default_params(
        self,
        params: dict | None = None,
    ) -> dict:
        _params: dict = dict(params or {})
        # An unfiltered call returns the latest rows,
        # which cut the newest date short
        if not any(_k in _params for _k in ("start_date", "end_date", self.date_param)):
            _today = IClock.current(self.timezone)
            _params["start_date"] = (_today - timedelta(days=self.lookback_days)).strftime("%Y%m%d")
            _params["end_date"] = _today.strftime("%Y%m%d")
        if _params.get(self.date_param):
            _params[self.date_param] = self._to_day(self.date_param, _params[self.date_param])
        _params.setdefault("fields", ",".join(self.origin))
        return _params

    def _window_dates(
        self,
        params: dict,
    ) -> list[str]:
        _end: str = (
            self._to_day("end_date", params["end_date"])
            if params.get("end_date")
            else IClock.current(self.timezone).strftime("%Y%m%d")
        )
        _start: str = self._to_day("start_date", params["start_date"]) if params.get("start_date") else _end
        _first: datetime = datetime.strptime(_start, "%Y%m%d")
        _last: datetime = datetime.strptime(_end, "%Y%m%d")
        if _first > _last:
            _msg: str = f"Param 'start_date' {_start} is after 'end_date' {_end}"
            raise ValueError(_msg)
        return [(_first + timedelta(days=_i)).strftime("%Y%m%d") for _i in range((_last - _first).days + 1)]

    # First and last trading day of the day or window in `params`, None when there is none
    def _open_window(
        self,
        params: dict,
    ) -> tuple[str, str] | None:
        if params.get(self.date_param):
            _first = _last = params[self.date_param]
        else:
            _days: list[str] = self._window_dates(params)
            _first, _last = _days[0], _days[-1]
        _calendar: pl.DataFrame = self.call(
            "trade_cal",
            {"exchange": "SSE", "start_date": _first, "end_date": _last, "is_open": "1", "fields": "cal_date"},
        )
        if _calendar.is_empty():
            return None
        _open: list[str] = sorted(_calendar["cal_date"].cast(pl.String).to_list())
        return _open[0], _open[-1]

    # One API call with its pages, none of the delta windowing
    def _fetch_once(
        self,
        params: dict,
    ) -> pl.DataFrame:
        return TushareDataset.fetch(self, params)

    def _fetch_each(
        self,
        calls: list[dict],
        label: str,
    ) -> pl.DataFrame:
        if len(calls) > 1:
            self.log_stream.info(f"Fetch {len(calls)} {label}")

        if self.max_workers > 1 and len(calls) > 1:
            _frames: list[pl.DataFrame] = self._fetch_parallel(calls, label)
        else:
            _frames = self._fetch_serial(calls, label)

        if not _frames:
            return pl.DataFrame()
        return pl.concat(
            _frames,
            how="vertical_relaxed",
        )

    def _fetch_serial(
        self,
        calls: list[dict],
        label: str,
    ) -> list[pl.DataFrame]:
        _frames: list[pl.DataFrame] = []
        for _i, _params in enumerate(calls, start=1):
            _frame: pl.DataFrame = self._fetch_once(_params)
            if not _frame.is_empty():
                _frames.append(_frame)
            if _i % 100 == 0:
                self.log_stream.info(f"Fetched {_i}/{len(calls)} {label}")
            if _i < len(calls):
                self._pause()
        return _frames

    # The first failure cancels the calls not yet started and is raised once the running ones end
    def _fetch_parallel(
        self,
        calls: list[dict],
        label: str,
    ) -> list[pl.DataFrame]:
        # Connect once here, so the threads do not race to renew the session
        self._check_session()

        _results: list[pl.DataFrame | None] = [None] * len(calls)
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(calls))) as _pool:
            _futures = {_pool.submit(self._fetch_once, _params): _i for _i, _params in enumerate(calls)}
            try:
                for _n, _future in enumerate(as_completed(_futures), start=1):
                    _results[_futures[_future]] = _future.result()
                    if _n % 100 == 0:
                        self.log_stream.info(f"Fetched {_n}/{len(calls)} {label}")
            except BaseException:
                for _future in _futures:
                    _future.cancel()
                raise
        return [_f for _f in _results if _f is not None and not _f.is_empty()]

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        _params: dict = self._default_params(params)

        if self.code_list is not None and not _params.get("ts_code"):
            if self.trading_days_only:
                _window = self._open_window(_params)
                if _window is None:
                    return pl.DataFrame()
                if not _params.get(self.date_param):
                    _params["start_date"], _params["end_date"] = _window
            _method, _listing_params = self.code_list
            _listing: pl.DataFrame = self.call(_method, {**_listing_params, "fields": "ts_code"})
            _codes: list[str] = [] if _listing.is_empty() else _listing["ts_code"].to_list()
            return self._fetch_each([{**_params, "ts_code": _c} for _c in _codes], "codes")

        if _params.get(self.date_param):
            return self._fetch_once(_params)

        _base: dict = {_k: _v for _k, _v in _params.items() if _k not in ("start_date", "end_date")}
        _days: list[str] = self._window_dates(_params)
        return self._fetch_each([{**_base, self.date_param: _d} for _d in _days], "dates")
