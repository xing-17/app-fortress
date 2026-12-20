from __future__ import annotations

from datetime import datetime, timedelta
from typing import ClassVar

import polars as pl

from app.internal.util.clock import IClock
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.coolant.coolant import Coolant
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaIndexMainDayline(TushareDeltaDataset):
    """
    Tushare main index daily indicator dataset, partitioned by date

    Tushare rejects a call with neither `trade_date` nor `ts_code`, and a window alone is not enough.
    The documentation lists 9 indexes, but a trade date returns about 38 (also CSI style and strategy indexes),
    so `fetch` loops over the dates of the window and keeps whatever Tushare returns, instead of looping over codes.
    A non-trade date returns nothing.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_index_main_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "index_dailybasic"
        paginate (Paginate):
            Pagination configuration, 3000 rows per page (the API maximum) and at most 10 pages
        coolant (Coolant):
            Sleep between two dates, 0.3 seconds keeps within 200 calls a minute

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch every date of the window and concatenate them. A given `trade_date` or `ts_code` is a single call.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast the indicators to float, add `date`.

    """

    name: ClassVar[str] = "delta_index_main_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare main index daily indicators (market value, turnover, PE, PB)."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="TS指数代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="total_mv",
            description="当日总市值(元)",
        ),
        ColumnAnnotation(
            name="float_mv",
            description="当日流通市值(元)",
        ),
        ColumnAnnotation(
            name="total_share",
            description="当日总股本(股)",
        ),
        ColumnAnnotation(
            name="float_share",
            description="当日流通股本(股)",
        ),
        ColumnAnnotation(
            name="free_share",
            description="当日自由流通股本(股)",
        ),
        ColumnAnnotation(
            name="turnover_rate",
            description="换手率",
        ),
        ColumnAnnotation(
            name="turnover_rate_f",
            description="换手率(基于自由流通股本)",
        ),
        ColumnAnnotation(
            name="pe",
            description="市盈率(总市值/最新年报归母普通股东净利润)",
        ),
        ColumnAnnotation(
            name="pe_ttm",
            description="市盈率TTM(最新价除以最近4个季度的每股收益)",
        ),
        ColumnAnnotation(
            name="pb",
            description="市净率(总市值/最新归母普通股东权益)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # TS指数代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "total_mv",  # 当日总市值(元)
        "float_mv",  # 当日流通市值(元)
        "total_share",  # 当日总股本(股)
        "float_share",  # 当日流通股本(股)
        "free_share",  # 当日自由流通股本(股)
        "turnover_rate",  # 换手率
        "turnover_rate_f",  # 换手率(基于自由流通股本)
        "pe",  # 市盈率
        "pe_ttm",  # 市盈率TTM
        "pb",  # 市净率
    ]
    method: ClassVar[str] = "index_dailybasic"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=3000,
        end_page=10,
    )
    coolant: ClassVar[Coolant] = Coolant(
        interval=0.3,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] retry: ClassVar[Retry]
    # [Inherited] lookback_days: ClassVar[int]

    def _window_dates(
        self,
        params: dict,
    ) -> list[str]:
        _start = self._param_value("start_date", params.get("start_date"))
        _end = self._param_value("end_date", params.get("end_date"))
        _start = _start or _end
        _end = _end or IClock.current(self.timezone).strftime("%Y%m%d")
        _first: datetime = datetime.strptime(str(_start), "%Y%m%d")
        _last: datetime = datetime.strptime(str(_end), "%Y%m%d")
        return [(_first + timedelta(days=_i)).strftime("%Y%m%d") for _i in range((_last - _first).days + 1)]

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        _params: dict = self._default_params(params)
        if _params.get("trade_date") or _params.get("ts_code"):
            return super().fetch(_params)

        _dates: list[str] = self._window_dates(_params)
        _base: dict = {_k: _v for _k, _v in _params.items() if _k not in ("start_date", "end_date")}
        self.log_stream.info(f"Fetch {len(_dates)} dates of {_dates[0]} .. {_dates[-1]}")

        _frames: list[pl.DataFrame] = []
        for _i, _date in enumerate(_dates, start=1):
            _frame: pl.DataFrame = super().fetch({**_base, "trade_date": _date})
            if not _frame.is_empty():
                _frames.append(_frame)
            if _i % 500 == 0:
                self.log_stream.info(f"Fetched {_i}/{len(_dates)} dates")
            if self.coolant:
                self.coolant.run()
            if self.jitter:
                self.jitter.run()

        if not _frames:
            return pl.DataFrame()
        return pl.concat(
            _frames,
            how="vertical_relaxed",
        )

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["trade_date"],
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=[
                "total_mv",
                "float_mv",
                "total_share",
                "float_share",
                "free_share",
                "turnover_rate",
                "turnover_rate_f",
                "pe",
                "pe_ttm",
                "pb",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
