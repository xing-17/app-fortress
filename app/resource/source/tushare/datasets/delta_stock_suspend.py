from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockSuspend(TushareDeltaDataset):
    """
    Tushare daily stock suspensions and resumptions, partitioned by date

    The last update at 21:28 China time arrives after the evening run.
    The next morning's run refreshes the previous day as well.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_suspend"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "suspend_d"
        paginate (Paginate):
            Pagination configuration, 5000 rows per page and at most 100 pages
        lookback_days (int):
            Include the previous calendar day by default.

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date`, preserve nullable intraday timing as text and add `date`.

    """

    name: ClassVar[str] = "delta_stock_suspend"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare 每日股票停复牌信息及日内停牌时段。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="trade_date", description="停复牌日期"),
        ColumnAnnotation(name="suspend_timing", description="日内停牌时段，非日内停牌时为空"),
        ColumnAnnotation(name="suspend_type", description="停复牌类型（S 停牌，R 复牌）"),
        ColumnAnnotation(name="date", description="数据日期，即交易日期(trade_date)"),
    ]
    origin: ClassVar[list[str]] = ["ts_code", "trade_date", "suspend_timing", "suspend_type"]
    method: ClassVar[str] = "suspend_d"
    paginate: ClassVar[Paginate] = Paginate(page_size=5000, end_page=100)
    lookback_days: ClassVar[int] = 1

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["trade_date"])
        if "suspend_timing" in df.columns:
            df = df.with_columns(pl.col("suspend_timing").cast(pl.String))
        return self._col_add_date(df)
