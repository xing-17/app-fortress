from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockBasicindicator(TushareDeltaDataset):
    """
    Tushare daily stock fundamentals, partitioned by date

    Tushare updates the indicators between 15:00 and 17:00 China time.
    The request explicitly includes the optional closing price status (`limit_status`).

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_basicindicator"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "daily_basic"
        paginate (Paginate):
            Pagination configuration, 6000 rows per page and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` as a date and derive the partition key `date` from it.
            Cast `limit_status` to an integer and the remaining numeric indicators to float.

    """

    name: ClassVar[str] = "delta_stock_basicindicator"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Tushare 股票每日基本面指标，北京时间 15:00–17:00 更新。"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="股票代码"),
        ColumnAnnotation(name="trade_date", description="交易日期"),
        ColumnAnnotation(name="close", description="收盘价"),
        ColumnAnnotation(name="turnover_rate", description="换手率（%）"),
        ColumnAnnotation(name="turnover_rate_f", description="自由流通股换手率（%）"),
        ColumnAnnotation(name="volume_ratio", description="量比"),
        ColumnAnnotation(name="pe", description="市盈率"),
        ColumnAnnotation(name="pe_ttm", description="滚动市盈率"),
        ColumnAnnotation(name="pb", description="市净率"),
        ColumnAnnotation(name="ps", description="市销率"),
        ColumnAnnotation(name="ps_ttm", description="滚动市销率"),
        ColumnAnnotation(name="dv_ratio", description="股息率（%）"),
        ColumnAnnotation(name="dv_ttm", description="滚动股息率（%）"),
        ColumnAnnotation(name="total_share", description="总股本（万股）"),
        ColumnAnnotation(name="float_share", description="流通股本（万股）"),
        ColumnAnnotation(name="free_share", description="自由流通股本（万股）"),
        ColumnAnnotation(name="total_mv", description="总市值（万元）"),
        ColumnAnnotation(name="circ_mv", description="流通市值（万元）"),
        ColumnAnnotation(
            name="limit_status", description="收盘状态（0平盘、1上涨、2涨停、3一字涨停、4下跌、5跌停、6一字跌停）"
        ),
        ColumnAnnotation(name="date", description="数据日期（交易日期）"),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",
        "trade_date",
        "close",
        "turnover_rate",
        "turnover_rate_f",
        "volume_ratio",
        "pe",
        "pe_ttm",
        "pb",
        "ps",
        "ps_ttm",
        "dv_ratio",
        "dv_ttm",
        "total_share",
        "float_share",
        "free_share",
        "total_mv",
        "circ_mv",
        "limit_status",
    ]
    method: ClassVar[str] = "daily_basic"
    paginate: ClassVar[Paginate] = Paginate(page_size=6000, end_page=100)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["trade_date"])
        df = self._col_ensure_float_columns(df, cols=self.origin[2:-1])
        if "limit_status" in df.columns:
            df = df.with_columns(pl.col("limit_status").cast(pl.Int64))
        return self._col_add_date(df)
