from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockDayline(TushareDeltaDataset):
    """
    Tushare unadjusted daily stock bars, partitioned by date

    Tushare publishes bars between 15:00 and 16:00 China time and omits suspended stocks.
    After-hours volume and turnover are reported separately in `ah_vol` and `ah_amount`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "daily"
        paginate (Paginate):
            Pagination configuration, 6000 rows per page and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` as a date and derive the partition key `date` from it.
            Cast prices, changes, volumes and turnover amounts to float.

    """

    name: ClassVar[str] = "delta_stock_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare 未复权日线，停牌期间无数据，北京时间 15:00–16:00 更新。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="trade_date", description="交易日期"),
        ColumnAnnotation(name="open", description="开盘价"),
        ColumnAnnotation(name="high", description="最高价"),
        ColumnAnnotation(name="low", description="最低价"),
        ColumnAnnotation(name="close", description="收盘价"),
        ColumnAnnotation(name="pre_close", description="除权昨收价"),
        ColumnAnnotation(name="change", description="涨跌额"),
        ColumnAnnotation(name="pct_chg", description="涨跌幅（%）"),
        ColumnAnnotation(name="vol", description="成交量（手，不含盘后）"),
        ColumnAnnotation(name="amount", description="成交额（千元，不含盘后）"),
        ColumnAnnotation(name="ah_vol", description="盘后成交量（手）"),
        ColumnAnnotation(name="ah_amount", description="盘后成交额（千元）"),
        ColumnAnnotation(name="date", description="数据日期（交易日期）"),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "pre_close",
        "change",
        "pct_chg",
        "vol",
        "amount",
        "ah_vol",
        "ah_amount",
    ]
    method: ClassVar[str] = "daily"
    paginate: ClassVar[Paginate] = Paginate(page_size=6000, end_page=100)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["trade_date"])
        df = self._col_ensure_float_columns(df, cols=self.origin[2:])
        return self._col_add_date(df)
