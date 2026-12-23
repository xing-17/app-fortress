from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockChips(TushareDeltaDataset):
    """
    Tushare A-share chip cost and winner rate dataset, partitioned by date

    One row per stock per trade date, `date` is `trade_date`. Tushare updates it around 18:00 to 19:00 China time,
    so the 20:30 run of the day has it. The data starts at 2018-02-01.
    The API needs a `ts_code`, so `fetch` lists the L, D and P stocks of `stock_basic` whose listing period
    overlaps the window and calls once per stock. A stock asks the whole window in one call, so a backfill
    is cheaper with a long window than with one run a day. The calls run in `max_workers` threads
    under one `rate_per_minute`.
    The trading calendar is asked first, a window with no trading day returns nothing and calls no stock.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_chips"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "cyq_perf"
        paginate (Paginate):
            Pagination configuration, 6000 rows per page (the API maximum) and at most 100 pages
        rate_per_minute (int):
            API calls a minute of all threads together, 240 is 80% of the 300 of the specialty data tier
        max_workers (int):
            Threads that fetch the stocks, 4

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Check the trading calendar, list the stocks and fetch one stock per call, a given `ts_code` is one call.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates, cast the costs and the winner rate to float and add `date`.

    """

    name: ClassVar[str] = "delta_stock_chips"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare A股每日筹码成本和胜率，约北京时间18:00至19:00更新。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="trade_date", description="交易日期"),
        ColumnAnnotation(name="his_low", description="历史最低价"),
        ColumnAnnotation(name="his_high", description="历史最高价"),
        ColumnAnnotation(name="cost_5pct", description="5分位成本"),
        ColumnAnnotation(name="cost_15pct", description="15分位成本"),
        ColumnAnnotation(name="cost_50pct", description="50分位成本"),
        ColumnAnnotation(name="cost_85pct", description="85分位成本"),
        ColumnAnnotation(name="cost_95pct", description="95分位成本"),
        ColumnAnnotation(name="weight_avg", description="加权平均成本"),
        ColumnAnnotation(name="winner_rate", description="胜率"),
        ColumnAnnotation(name="date", description="数据日期（交易日期）"),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",
        "trade_date",
        "his_low",
        "his_high",
        "cost_5pct",
        "cost_15pct",
        "cost_50pct",
        "cost_85pct",
        "cost_95pct",
        "weight_avg",
        "winner_rate",
    ]
    method: ClassVar[str] = "cyq_perf"
    paginate: ClassVar[Paginate] = Paginate(page_size=6000, end_page=100)
    # Use 80% of the 300 requests/minute specialty data tier across all workers.
    rate_per_minute: ClassVar[int | None] = 240
    max_workers: ClassVar[int] = 4

    def fetch(self, params: dict | None = None) -> pl.DataFrame:
        query = self._default_params(params)
        day = query.get("trade_date")
        if day:
            query.pop("start_date", None)
            query.pop("end_date", None)
            first = last = day
        else:
            days = self._window_dates(query)
            first, last = days[0], days[-1]
            query.update(start_date=first, end_date=last)
        if query.get("ts_code"):
            return self._fetch_once(query)

        window = self._open_window(query)
        if window is None:
            return pl.DataFrame()
        first, last = window
        if not day:
            query.update(start_date=first, end_date=last)

        # Include delisted stocks whose listing period overlaps a historical window.
        codes: dict[str, None] = {}
        for status in ("L", "D", "P"):
            listing = self.call("stock_basic", {"list_status": status, "fields": "ts_code,list_date,delist_date"})
            for row in listing.iter_rows(named=True):
                if row["list_date"] and row["list_date"] > last:
                    continue
                if row["delist_date"] and row["delist_date"] < first:
                    continue
                codes[row["ts_code"]] = None
        return self._fetch_each([{**query, "ts_code": code} for code in codes], "stocks")

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["trade_date"])
        df = self._col_ensure_float_columns(df, cols=self.origin[2:])
        return self._col_add_date(df)
