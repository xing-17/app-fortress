from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaOptionDayline(TushareDeltaDataset):
    """
    Tushare options dayline dataset, partitioned by date

    One call returns every contract of every exchange, about 27000 rows a trade date of which the commodity
    options are most (SSE and SZSE ETF options and CFFEX index options are about 2000), so a date takes 2 pages.
    The contract terms (strike, maturity ...) are not in this dataset, they are in Tushare `opt_basic`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_option_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "opt_daily"
        paginate (Paginate):
            Pagination configuration, 15000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast prices, volume, amount and open interest to float, add `date`.

    """

    name: ClassVar[str] = "delta_option_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = (
        "Dataset for Tushare options daily bars of all exchanges, with settlement and open interest."
    )
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="TS合约代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="exchange",
            description="交易市场",
        ),
        ColumnAnnotation(
            name="pre_settle",
            description="昨结算价",
        ),
        ColumnAnnotation(
            name="pre_close",
            description="前收盘价",
        ),
        ColumnAnnotation(
            name="open",
            description="开盘价",
        ),
        ColumnAnnotation(
            name="high",
            description="最高价",
        ),
        ColumnAnnotation(
            name="low",
            description="最低价",
        ),
        ColumnAnnotation(
            name="close",
            description="收盘价",
        ),
        ColumnAnnotation(
            name="settle",
            description="结算价",
        ),
        ColumnAnnotation(
            name="vol",
            description="成交量(手)",
        ),
        ColumnAnnotation(
            name="amount",
            description="成交金额(万元)",
        ),
        ColumnAnnotation(
            name="oi",
            description="持仓量(手)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # TS合约代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "exchange",  # 交易市场
        "pre_settle",  # 昨结算价
        "pre_close",  # 前收盘价
        "open",  # 开盘价
        "high",  # 最高价
        "low",  # 最低价
        "close",  # 收盘价
        "settle",  # 结算价
        "vol",  # 成交量(手)
        "amount",  # 成交金额(万元)
        "oi",  # 持仓量(手)
    ]
    method: ClassVar[str] = "opt_daily"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=15000,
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
            cols=[
                "pre_settle",
                "pre_close",
                "open",
                "high",
                "low",
                "close",
                "settle",
                "vol",
                "amount",
                "oi",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
