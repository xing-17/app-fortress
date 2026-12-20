from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaETFAdjfactor(TushareDeltaDataset):
    """
    Tushare ETF adjustment factor dataset, partitioned by date

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_etf_adjfactor"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fund_adj"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast `adj_factor` to float, add `date`.

    """

    name: ClassVar[str] = "delta_etf_adjfactor"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare ETF adjustment factors."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="ts基金代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="adj_factor",
            description="复权因子",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # ts基金代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "adj_factor",  # 复权因子
    ]
    method: ClassVar[str] = "fund_adj"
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
            cols=["adj_factor"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
