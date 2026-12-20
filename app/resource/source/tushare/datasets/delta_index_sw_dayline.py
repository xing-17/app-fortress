from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaIndexSWDayline(TushareDeltaDataset):
    """
    Tushare SW (申万) industry index dayline dataset (2021 version), partitioned by date

    `ts_code` is optional for the API, so one call returns every SW index of the window.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_index_sw_dayline"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "sw_daily"
        paginate (Paginate):
            Pagination configuration, 4000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast prices, volume, amount, ratios and market values to float, add `date`.

    """

    name: ClassVar[str] = "delta_index_sw_dayline"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = (
        "Dataset for Tushare SW industry index dayline bars, updated at 18:30 of the trade date."
    )
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="指数代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="name",
            description="指数名称",
        ),
        ColumnAnnotation(
            name="open",
            description="开盘点位",
        ),
        ColumnAnnotation(
            name="low",
            description="最低点位",
        ),
        ColumnAnnotation(
            name="high",
            description="最高点位",
        ),
        ColumnAnnotation(
            name="close",
            description="收盘点位",
        ),
        ColumnAnnotation(
            name="change",
            description="涨跌点位",
        ),
        ColumnAnnotation(
            name="pct_change",
            description="涨跌幅(%)",
        ),
        ColumnAnnotation(
            name="vol",
            description="成交量(万股)",
        ),
        ColumnAnnotation(
            name="amount",
            description="成交额(万元)",
        ),
        ColumnAnnotation(
            name="pe",
            description="市盈率",
        ),
        ColumnAnnotation(
            name="pb",
            description="市净率",
        ),
        ColumnAnnotation(
            name="float_mv",
            description="流通市值(万元)",
        ),
        ColumnAnnotation(
            name="total_mv",
            description="总市值(万元)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # 指数代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "name",  # 指数名称
        "open",  # 开盘点位
        "low",  # 最低点位
        "high",  # 最高点位
        "close",  # 收盘点位
        "change",  # 涨跌点位
        "pct_change",  # 涨跌幅(%)
        "vol",  # 成交量(万股)
        "amount",  # 成交额(万元)
        "pe",  # 市盈率
        "pb",  # 市净率
        "float_mv",  # 流通市值(万元)
        "total_mv",  # 总市值(万元)
    ]
    method: ClassVar[str] = "sw_daily"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=4000,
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
                "open",
                "low",
                "high",
                "close",
                "change",
                "pct_change",
                "vol",
                "amount",
                "pe",
                "pb",
                "float_mv",
                "total_mv",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
