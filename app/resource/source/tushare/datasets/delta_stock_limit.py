from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaStockLimit(TushareDeltaDataset):
    """
    Tushare stock daily price limit dataset, partitioned by date

    Tushare publishes limits around 09:00 China time. The API covers A shares, B shares and funds.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_stock_limit"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "stk_limit"
        paginate (Paginate):
            Pagination configuration, 5800 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast the prices to float, add `date`.

    """

    name: ClassVar[str] = "delta_stock_limit"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare stock daily price limits, updated at 09:00 of the trade date."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="证券代码",
        ),
        ColumnAnnotation(
            name="pre_close",
            description="昨日收盘价",
        ),
        ColumnAnnotation(
            name="up_limit",
            description="涨停价",
        ),
        ColumnAnnotation(
            name="down_limit",
            description="跌停价",
        ),
        ColumnAnnotation(
            name="asset_type",
            description="资产类型",
        ),
        ColumnAnnotation(
            name="exchange",
            description="交易所(SSE上交所 SZSE深交所 BSE北交所)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # 证券代码
        "pre_close",  # 昨日收盘价
        "up_limit",  # 涨停价
        "down_limit",  # 跌停价
        "asset_type",  # 资产类型
        "exchange",  # 交易所(SSE上交所 SZSE深交所 BSE北交所)
    ]
    method: ClassVar[str] = "stk_limit"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=5800,
        end_page=100,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["trade_date"],
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=["pre_close", "up_limit", "down_limit"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
