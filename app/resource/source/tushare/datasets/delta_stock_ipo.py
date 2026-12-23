from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockIPO(TushareDeltaDataset):
    """
    Tushare new share dataset, partitioned by the subscription date `ipo_date`

    A row is written on its `ipo_date` with `issue_date` empty and `ballot` still the placeholder 0,
    and these two are filled in only in the days after. The listing comes 9 to 13 calendar days after `ipo_date`,
    so the default run goes back `lookback_days = 20` (the 13 days with margin) and rewrites those partitions.
    The API takes a window of `ipo_date` and not a day, so one day is asked as `start_date` = `end_date`.
    Tushare also returns the issues of the coming days, their price, `pe` and `funds` are 0 until they are set.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_ipo"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "new_share"
        date_param (str):
            Name of the param of one day, "ipo_date", sent as `start_date` and `end_date`
        paginate (Paginate):
            Pagination configuration, 2000 rows per page and at most 100 pages
        lookback_days (int):
            Days before today a default run starts from, 20

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `ipo_date` and `issue_date` into dates, cast the amounts, price, `pe`, `funds` and `ballot`
            to float and add `date`.

    """

    name: ClassVar[str] = "delta_stock_ipo"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare 新股发行，按上网发行日期分区。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="sub_code", description="申购代码"),
        ColumnAnnotation(name="name", description="股票名称"),
        ColumnAnnotation(name="ipo_date", description="上网发行日期"),
        ColumnAnnotation(name="issue_date", description="上市日期"),
        ColumnAnnotation(name="amount", description="发行总量（万股）"),
        ColumnAnnotation(name="market_amount", description="上网发行总量（万股）"),
        ColumnAnnotation(name="price", description="发行价格"),
        ColumnAnnotation(name="pe", description="市盈率"),
        ColumnAnnotation(name="limit_amount", description="个人申购上限（万股）"),
        ColumnAnnotation(name="funds", description="募集资金（亿元）"),
        ColumnAnnotation(name="ballot", description="中签率"),
        ColumnAnnotation(name="date", description="数据日期（ipo_date）"),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",
        "sub_code",
        "name",
        "ipo_date",
        "issue_date",
        "amount",
        "market_amount",
        "price",
        "pe",
        "limit_amount",
        "funds",
        "ballot",
    ]
    method: ClassVar[str] = "new_share"
    date_param: ClassVar[str] = "ipo_date"
    paginate: ClassVar[Paginate] = Paginate(page_size=2000, end_page=100)
    # Listing date comes 9~13 days after ipo_date (observed 2026-12), 20 keeps margin
    lookback_days: ClassVar[int] = 20

    def _fetch_once(self, params: dict) -> pl.DataFrame:
        query = params.copy()
        day = query.pop(self.date_param)
        return super()._fetch_once({**query, "start_date": day, "end_date": day})

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["ipo_date", "issue_date"])
        df = self._col_ensure_float_columns(
            df, cols=["amount", "market_amount", "price", "pe", "limit_amount", "funds", "ballot"]
        )
        return self._col_add_date(df, column="ipo_date")
