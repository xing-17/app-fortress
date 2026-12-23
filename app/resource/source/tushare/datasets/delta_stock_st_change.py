from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockSTChange(TushareDeltaDataset):
    """
    Tushare ST risk warning change dataset, partitioned by the publication date

    One row per change (put under ST, lifted, changed to *ST and so on), `date` is `pub_date`,
    the day the company published it, `imp_date` is the day it takes effect and may be later.
    The API takes one `pub_date` a call. The list of stocks that are ST each day is `delta_stock_st`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_st_change"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "st"
        date_param (str):
            Name of the param of one day, "pub_date"
        paginate (Paginate):
            Pagination configuration, 1000 rows per page and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `pub_date` and `imp_date` into dates and add `date`.

    """

    name: ClassVar[str] = "delta_stock_st_change"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare ST风险警示变更，按发布日期分区。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="name", description="股票名称"),
        ColumnAnnotation(name="pub_date", description="发布日期"),
        ColumnAnnotation(name="imp_date", description="实施日期"),
        ColumnAnnotation(name="st_type", description="变更类型"),
        ColumnAnnotation(name="st_reason", description="变更原因"),
        ColumnAnnotation(name="st_explain", description="变更详细原因"),
        ColumnAnnotation(name="date", description="数据日期（pub_date）"),
    ]
    origin: ClassVar[list[str]] = ["ts_code", "name", "pub_date", "imp_date", "st_type", "st_reason", "st_explain"]
    method: ClassVar[str] = "st"
    date_param: ClassVar[str] = "pub_date"
    paginate: ClassVar[Paginate] = Paginate(page_size=1000, end_page=100)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["pub_date", "imp_date"])
        return self._col_add_date(df, column="pub_date")
