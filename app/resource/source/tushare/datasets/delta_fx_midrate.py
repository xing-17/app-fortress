from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaFxMidrate(TushareDeltaDataset):
    """
    Tushare CNY central parity rate dataset (人民币汇率中间价, CFETS), partitioned by date

    `ts_code` is optional for the API, so one call returns every currency of the window.
    The unit follows the quote of the pair, see the column annotation of `mid_rate`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_fx_midrate"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fx_midrate"
        paginate (Paginate):
            Pagination configuration, 3000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast `mid_rate` to float, add `date`.

    """

    name: ClassVar[str] = "delta_fx_midrate"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare CNY central parity rates against 25 currencies."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="币对(如USDCNY为人民币/100外币，CNYMYR为外币/100人民币)",
        ),
        ColumnAnnotation(
            name="mid_rate",
            description="汇率中间价(单位随币对标价方式)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # 币对
        "mid_rate",  # 汇率中间价
    ]
    method: ClassVar[str] = "fx_midrate"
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
            cols=["mid_rate"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
