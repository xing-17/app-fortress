from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaFutureDayline(TushareDeltaDataset):
    """
    Tushare futures dayline dataset, partitioned by date

    One call returns every contract of every exchange (about 1100 rows a trade date, CFFEX index futures
    IF/IC/IM/IH included, tell the exchange by the `ts_code` suffix such as `.CFX`).

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_future_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fut_daily"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast prices, changes, volume, amount and open interest to float, add `date`.

    """

    name: ClassVar[str] = "delta_future_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = (
        "Dataset for Tushare futures daily bars of all exchanges, with settlement and open interest."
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
            name="pre_close",
            description="昨收盘价",
        ),
        ColumnAnnotation(
            name="pre_settle",
            description="昨结算价",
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
            name="change1",
            description="涨跌1(收盘价-昨结算价)",
        ),
        ColumnAnnotation(
            name="change2",
            description="涨跌2(结算价-昨结算价)",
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
            name="oi_chg",
            description="持仓量变化",
        ),
        ColumnAnnotation(
            name="delv_settle",
            description="交割结算价",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # TS合约代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "pre_close",  # 昨收盘价
        "pre_settle",  # 昨结算价
        "open",  # 开盘价
        "high",  # 最高价
        "low",  # 最低价
        "close",  # 收盘价
        "settle",  # 结算价
        "change1",  # 涨跌1
        "change2",  # 涨跌2
        "vol",  # 成交量(手)
        "amount",  # 成交金额(万元)
        "oi",  # 持仓量(手)
        "oi_chg",  # 持仓量变化
        "delv_settle",  # 交割结算价
    ]
    method: ClassVar[str] = "fut_daily"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=2000,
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
                "pre_close",
                "pre_settle",
                "open",
                "high",
                "low",
                "close",
                "settle",
                "change1",
                "change2",
                "vol",
                "amount",
                "oi",
                "oi_chg",
                "delv_settle",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
