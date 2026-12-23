from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockRewards(TushareDeltaDataset):
    """
    Tushare management reward and shareholding dataset, partitioned by the announcement date

    `date` is `ann_date`. The API takes only stock codes and a reporting period `end_date`, it has no
    announcement window, so `fetch` lists the L, D and P stocks of `stock_basic`, calls 5 stocks at a time,
    and keeps the rows whose `ann_date` is in the window. Every run goes through all the stocks,
    so a backfill is cheaper with one long window than with one run a day.
    An announcement can come on a day that is not a trading day, so the trading calendar is not used.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_rewards"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "stk_rewards"
        date_param (str):
            Name of the param of one day, "ann_date", it is filtered here and not sent
        paginate (Paginate):
            Pagination configuration, 1000 rows per page and at most 100 pages
        rate_per_minute (int):
            API calls a minute, 100

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch the stocks in batches of 5 and keep the rows announced in the window, a given `ts_code` is one call.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `ann_date` and `end_date` into dates, cast `reward` and `hold_vol` to float and add `date`.

    """

    name: ClassVar[str] = "delta_stock_rewards"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare 管理层薪酬和持股，按公告日期分区。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="ann_date", description="公告日期"),
        ColumnAnnotation(name="end_date", description="报告期截止日期"),
        ColumnAnnotation(name="name", description="姓名"),
        ColumnAnnotation(name="title", description="职务"),
        ColumnAnnotation(name="reward", description="报酬（元）"),
        ColumnAnnotation(name="hold_vol", description="持股数（股）"),
        ColumnAnnotation(name="date", description="数据日期（ann_date）"),
    ]
    origin: ClassVar[list[str]] = ["ts_code", "ann_date", "end_date", "name", "title", "reward", "hold_vol"]
    method: ClassVar[str] = "stk_rewards"
    date_param: ClassVar[str] = "ann_date"
    paginate: ClassVar[Paginate] = Paginate(page_size=1000, end_page=100)

    rate_per_minute: ClassVar[int | None] = 100

    def fetch(self, params: dict | None = None) -> pl.DataFrame:
        query = self._default_params(params)
        day = query.pop("ann_date", None)
        days = [day] if day else self._window_dates(query)
        # The API's end_date is a reporting period, not an announcement window.
        query.pop("start_date", None)
        query.pop("end_date", None)
        query["_window"] = (days[0], days[-1])
        if query.get("ts_code"):
            return self._fetch_once(query)

        codes = []
        for status in ("L", "D", "P"):
            listing = self.call("stock_basic", {"list_status": status, "fields": "ts_code"})
            if not listing.is_empty():
                codes.extend(listing["ts_code"].to_list())
        batches = [{**query, "ts_code": ",".join(codes[i : i + 5])} for i in range(0, len(codes), 5)]
        return self._fetch_each(batches, "stock batches")

    def _fetch_once(self, params: dict) -> pl.DataFrame:
        # The API's end_date is a reporting period, not an announcement window.
        query = params.copy()
        first, last = query.pop("_window")
        frame = super()._fetch_once(query)
        if frame.is_empty():
            return frame
        return frame.filter(pl.col("ann_date").cast(pl.String).is_between(pl.lit(first), pl.lit(last)))

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["ann_date", "end_date"])
        df = self._col_ensure_float_columns(df, cols=["reward", "hold_vol"])
        return self._col_add_date(df, column="ann_date")
