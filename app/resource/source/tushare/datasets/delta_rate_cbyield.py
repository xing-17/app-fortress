from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaRateCbyield(TushareDeltaDataset):
    """
    Tushare China government bond yield curve dataset (中债国债收益率曲线), partitioned by date

    One trade date has about a thousand rows, one per curve type (maturity or spot) and term.
    `yc_cb` is a separate permission of Tushare, a token without it fails the run, ask the Tushare group for it.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_rate_cbyield"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "yc_cb"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates, cast `curve_term` and `yield` to float, add `date`.

    """

    name: ClassVar[str] = "delta_rate_cbyield"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare China government bond yield curves, maturity and spot."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="曲线编码",
        ),
        ColumnAnnotation(
            name="curve_name",
            description="曲线名称",
        ),
        ColumnAnnotation(
            name="curve_type",
            description="曲线类型(0到期 1即期)",
        ),
        ColumnAnnotation(
            name="curve_term",
            description="期限(年)",
        ),
        ColumnAnnotation(
            name="yield",
            description="收益率(%)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # 曲线编码
        "curve_name",  # 曲线名称
        "curve_type",  # 曲线类型：0-到期，1-即期
        "curve_term",  # 期限(年)
        "yield",  # 收益率(%)
    ]
    method: ClassVar[str] = "yc_cb"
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
            cols=["curve_term", "yield"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
