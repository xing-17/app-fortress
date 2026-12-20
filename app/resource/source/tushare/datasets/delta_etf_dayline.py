from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaETFDayline(TushareDeltaDataset):
    """
    Tushare ETF dayline dataset, partitioned by date

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_etf_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fund_daily"
        paginate (Paginate):
            Pagination configuration, 5000 rows per page and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast prices, volume and amount to float, add `date`.

    """

    name: ClassVar[str] = "delta_etf_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare ETF dayline bars."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="TS代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="open",
            description="开盘价(元)",
        ),
        ColumnAnnotation(
            name="high",
            description="最高价(元)",
        ),
        ColumnAnnotation(
            name="low",
            description="最低价(元)",
        ),
        ColumnAnnotation(
            name="close",
            description="收盘价(元)",
        ),
        ColumnAnnotation(
            name="pre_close",
            description="昨收盘价(元)",
        ),
        ColumnAnnotation(
            name="change",
            description="涨跌额(元)",
        ),
        ColumnAnnotation(
            name="pct_chg",
            description="涨跌幅(%)",
        ),
        ColumnAnnotation(
            name="vol",
            description="成交量(手)",
        ),
        ColumnAnnotation(
            name="amount",
            description="成交额(千元)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # TS代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "open",  # 开盘价(元)
        "high",  # 最高价(元)
        "low",  # 最低价(元)
        "close",  # 收盘价(元)
        "pre_close",  # 昨收盘价(元)
        "change",  # 涨跌额(元)
        "pct_chg",  # 涨跌幅(%)
        "vol",  # 成交量(手)
        "amount",  # 成交额(千元)
    ]
    method: ClassVar[str] = "fund_daily"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=5000,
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
            cols=["open", "high", "low", "close", "pre_close", "change", "pct_chg", "vol", "amount"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
