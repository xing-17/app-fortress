from __future__ import annotations

from datetime import datetime, timedelta
from typing import ClassVar

import polars as pl

from app.internal.util.clock import IClock
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.coolant.coolant import Coolant
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset, TushareDeltaDataset


class DeltaFundDividend(TushareDeltaDataset):
    """
    Tushare public fund (incl. ETF) dividend dataset, partitioned by date

    `date` is the announcement date `ann_date`, the day the dividend became known, not the ex-dividend date.
    The API takes one of `ann_date`, `ex_date`, `pay_date` and `ts_code` and has no window, so `fetch` loops
    over the days of the window with `ann_date`. A day with no announcement returns nothing.
    The price adjustment of an ex-dividend date is already in `delta_etf_adjfactor`, this is the cash.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_fund_dividend"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fund_div"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page and at most 100 pages
        coolant (Coolant):
            Sleep between two days, 0.3 seconds

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch every day of the window and concatenate them. A given `ann_date`, `ex_date`, `pay_date`
            or `ts_code` is a single call.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse the dates, cast the amounts to float, `date` is `ann_date`.

    """

    name: ClassVar[str] = "delta_fund_dividend"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare public fund and ETF dividends, partitioned by announcement date."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="基金代码",
        ),
        ColumnAnnotation(
            name="ann_date",
            description="公告日期",
        ),
        ColumnAnnotation(
            name="imp_anndate",
            description="分红实施公告日",
        ),
        ColumnAnnotation(
            name="base_date",
            description="分配收益基准日",
        ),
        ColumnAnnotation(
            name="div_proc",
            description="方案进度",
        ),
        ColumnAnnotation(
            name="record_date",
            description="权益登记日",
        ),
        ColumnAnnotation(
            name="ex_date",
            description="除息日",
        ),
        ColumnAnnotation(
            name="pay_date",
            description="派息日",
        ),
        ColumnAnnotation(
            name="earpay_date",
            description="收益支付日",
        ),
        ColumnAnnotation(
            name="net_ex_date",
            description="净值除权日",
        ),
        ColumnAnnotation(
            name="div_cash",
            description="每份基金份额派息(元)",
        ),
        ColumnAnnotation(
            name="base_unit",
            description="基准基金份额(万份)",
        ),
        ColumnAnnotation(
            name="ear_distr",
            description="可分配收益(元)",
        ),
        ColumnAnnotation(
            name="ear_amount",
            description="收益分配金额(元)",
        ),
        ColumnAnnotation(
            name="account_date",
            description="红利再投资到账日",
        ),
        ColumnAnnotation(
            name="base_year",
            description="份额基准年度",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即公告日期(ann_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # 基金代码
        "ann_date",  # 公告日期(格式：YYYYMMDD)
        "imp_anndate",  # 分红实施公告日
        "base_date",  # 分配收益基准日
        "div_proc",  # 方案进度
        "record_date",  # 权益登记日
        "ex_date",  # 除息日
        "pay_date",  # 派息日
        "earpay_date",  # 收益支付日
        "net_ex_date",  # 净值除权日
        "div_cash",  # 每份基金份额派息(元)
        "base_unit",  # 基准基金份额(万份)
        "ear_distr",  # 可分配收益(元)
        "ear_amount",  # 收益分配金额(元)
        "account_date",  # 红利再投资到账日
        "base_year",  # 份额基准年度
    ]
    method: ClassVar[str] = "fund_div"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=2000,
        end_page=100,
    )
    coolant: ClassVar[Coolant] = Coolant(
        interval=0.3,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] retry: ClassVar[Retry]

    # The API takes exactly one of these
    _FILTERS: ClassVar[tuple[str, ...]] = ("ann_date", "ex_date", "pay_date", "ts_code")
    _DATES: ClassVar[list[str]] = [
        "ann_date",
        "imp_anndate",
        "base_date",
        "record_date",
        "ex_date",
        "pay_date",
        "earpay_date",
        "net_ex_date",
        "account_date",
    ]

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
        _params: dict = dict(params or {})
        if any(_k in _params for _k in self._FILTERS):
            return TushareDataset.fetch(self, {"fields": ",".join(self.origin), **_params})

        _params = self._default_params(_params)
        _dates: list[str] = self._window_dates(_params)
        _base: dict = {_k: _v for _k, _v in _params.items() if _k not in ("start_date", "end_date")}
        self.log_stream.info(f"Fetch {len(_dates)} dates of {_dates[0]} .. {_dates[-1]}")

        _frames: list[pl.DataFrame] = []
        for _i, _date in enumerate(_dates, start=1):
            _frame: pl.DataFrame = TushareDataset.fetch(self, {**_base, "ann_date": _date})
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
            cols=self._DATES,
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=["div_cash", "base_unit", "ear_distr", "ear_amount"],
        )
        df: pl.DataFrame = self._col_add_date(df, column="ann_date")
        return df
