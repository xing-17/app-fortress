from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaETFLimit(TushareDeltaDataset):
    """
    Tushare ETF daily price limit dataset, partitioned by date

    Tushare publishes the limits of a trade date at about 08:40 (China time) of that day,
    so a run before 08:40 has no data for today yet.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_etf_limit"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "etf_limit"
        paginate (Paginate):
            Pagination configuration, 3000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast the prices to float, add `date`.

    """

    name: ClassVar[str] = "delta_etf_limit"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare ETF daily price limits, updated at 08:40 of the trade date."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="合约代码",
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
            description="类型(ETF)",
        ),
        ColumnAnnotation(
            name="exchange",
            description="交易所(SSE上交所 SZSE深交所)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # 合约代码
        "pre_close",  # 昨日收盘价
        "up_limit",  # 涨停价
        "down_limit",  # 跌停价
        "asset_type",  # 类型(ETF)
        "exchange",  # 交易所(SSE上交所 SZSE深交所)
    ]
    method: ClassVar[str] = "etf_limit"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=3000,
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
