from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockAdjfactor(TushareDeltaDataset):
    """
    Tushare daily stock adjustment factors, partitioned by date

    Tushare publishes the current trading day's factors between 09:15 and 09:20 China time.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_adjfactor"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "adj_factor"
        paginate (Paginate):
            Pagination configuration, 5000 rows per page and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` as a date and derive the partition key `date` from it.
            Cast `adj_factor` to float.

    """

    name: ClassVar[str] = "delta_stock_adjfactor"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare 股票复权因子，北京时间 09:15–09:20 更新。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="trade_date", description="交易日期"),
        ColumnAnnotation(name="adj_factor", description="复权因子"),
        ColumnAnnotation(name="date", description="数据日期（交易日期）"),
    ]
    origin: ClassVar[list[str]] = ["ts_code", "trade_date", "adj_factor"]
    method: ClassVar[str] = "adj_factor"
    paginate: ClassVar[Paginate] = Paginate(page_size=5000, end_page=100)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["trade_date"])
        df = self._col_ensure_float_columns(df, cols=self.origin[2:])
        return self._col_add_date(df)
