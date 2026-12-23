from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockST(TushareDeltaDataset):
    """
    Tushare daily ST stock list dataset, partitioned by date

    The stocks that are ST on a trade date, one row per stock per trade date, `date` is `trade_date`.
    Tushare updates it at 09:20 China time of the day, before the market opens, so the run of the day
    is the premarket job at 09:25 and not the 20:30 one. The history starts at 2000-01-01.
    The risk warning changes themselves are in `delta_stock_st_change`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_st"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "stock_st"
        paginate (Paginate):
            Pagination configuration, 1000 rows per page and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and add `date`.

    """

    name: ClassVar[str] = "delta_stock_st"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare ST stock list, updated daily at 09:20 Asia/Shanghai (premarket)."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="name", description="股票名称"),
        ColumnAnnotation(name="trade_date", description="交易日期"),
        ColumnAnnotation(name="type", description="类型"),
        ColumnAnnotation(name="type_name", description="类型名称"),
        ColumnAnnotation(name="date", description="数据日期，即交易日期(trade_date)"),
    ]
    origin: ClassVar[list[str]] = ["ts_code", "name", "trade_date", "type", "type_name"]
    method: ClassVar[str] = "stock_st"
    paginate: ClassVar[Paginate] = Paginate(page_size=1000, end_page=100)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return self._col_add_date(self._col_format_date_value(df, cols=["trade_date"]))
