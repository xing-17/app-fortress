from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaIndexGlobalMainDayline(TushareDeltaDataset):
    """
    Tushare global main index dayline dataset, partitioned by date

    `ts_code` is optional for the API, so one call returns every global index of the window.
    `vol` and `amount` are empty for most indexes.
    The US indexes close at about 05:00 (China time) of the next day, so the evening run has no data of them
    for today. The run of the next morning sets `lookback_days = 1` to reach yesterday and rewrite that partition.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_index_global_main_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "index_global"
        paginate (Paginate):
            Pagination configuration, 4000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast prices, changes, swing, volume and amount to float, add `date`.

    """

    name: ClassVar[str] = "delta_index_global_main_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare global main index dayline bars (HSI, DJI, SPX, IXIC, N225, etc.)."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="TS指数代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日",
        ),
        ColumnAnnotation(
            name="open",
            description="开盘点位",
        ),
        ColumnAnnotation(
            name="close",
            description="收盘点位",
        ),
        ColumnAnnotation(
            name="high",
            description="最高点位",
        ),
        ColumnAnnotation(
            name="low",
            description="最低点位",
        ),
        ColumnAnnotation(
            name="pre_close",
            description="昨日收盘点",
        ),
        ColumnAnnotation(
            name="change",
            description="涨跌点位",
        ),
        ColumnAnnotation(
            name="pct_chg",
            description="涨跌幅(%)",
        ),
        ColumnAnnotation(
            name="swing",
            description="振幅",
        ),
        ColumnAnnotation(
            name="vol",
            description="成交量(大部分无此项数据)",
        ),
        ColumnAnnotation(
            name="amount",
            description="成交额(大部分无此项数据)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # TS指数代码
        "trade_date",  # 交易日(格式：YYYYMMDD)
        "open",  # 开盘点位
        "close",  # 收盘点位
        "high",  # 最高点位
        "low",  # 最低点位
        "pre_close",  # 昨日收盘点
        "change",  # 涨跌点位
        "pct_chg",  # 涨跌幅(%)
        "swing",  # 振幅
        "vol",  # 成交量(大部分无此项数据)
        "amount",  # 成交额(大部分无此项数据)
    ]
    method: ClassVar[str] = "index_global"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=4000,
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
                "open",
                "close",
                "high",
                "low",
                "pre_close",
                "change",
                "pct_chg",
                "swing",
                "vol",
                "amount",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
