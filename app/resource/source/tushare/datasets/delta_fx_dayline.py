from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaFxDayline(TushareDeltaDataset):
    """
    Tushare overseas FX dayline dataset (FXCM), partitioned by date

    `ts_code` is optional for the API, so one call returns every symbol of the window. Besides currency pairs
    (e.g. USDCNH.FXCM) FXCM lists indexes, bonds and rates (e.g. VOLX, SONIA3M), all of them are kept.
    `trade_date` is the GMT date of the bar, it is what the partition takes.
    A GMT day ends at 08:00 (China time) of the next day, so the bar of a run in the evening is not complete.
    The run of the next morning sets `lookback_days = 1` to reach yesterday and rewrite that partition.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_fx_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fx_daily"
        paginate (Paginate):
            Pagination configuration, 1000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast the quotes to float, add `date`.

    """

    name: ClassVar[str] = "delta_fx_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare overseas FX daily bars from FXCM, bid and ask quotes."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="外汇代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期(GMT)",
        ),
        ColumnAnnotation(
            name="bid_open",
            description="买入开盘价",
        ),
        ColumnAnnotation(
            name="bid_close",
            description="买入收盘价",
        ),
        ColumnAnnotation(
            name="bid_high",
            description="买入最高价",
        ),
        ColumnAnnotation(
            name="bid_low",
            description="买入最低价",
        ),
        ColumnAnnotation(
            name="ask_open",
            description="卖出开盘价",
        ),
        ColumnAnnotation(
            name="ask_close",
            description="卖出收盘价",
        ),
        ColumnAnnotation(
            name="ask_high",
            description="卖出最高价",
        ),
        ColumnAnnotation(
            name="ask_low",
            description="卖出最低价",
        ),
        ColumnAnnotation(
            name="tick_qty",
            description="报价笔数",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # 外汇代码
        "trade_date",  # 交易日期(格式：YYYYMMDD，GMT)
        "bid_open",  # 买入开盘价
        "bid_close",  # 买入收盘价
        "bid_high",  # 买入最高价
        "bid_low",  # 买入最低价
        "ask_open",  # 卖出开盘价
        "ask_close",  # 卖出收盘价
        "ask_high",  # 卖出最高价
        "ask_low",  # 卖出最低价
        "tick_qty",  # 报价笔数
    ]
    method: ClassVar[str] = "fx_daily"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=1000,
        end_page=100,
    )
    lookback_days: ClassVar[int] = 1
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
                "bid_open",
                "bid_close",
                "bid_high",
                "bid_low",
                "ask_open",
                "ask_close",
                "ask_high",
                "ask_low",
                "tick_qty",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
