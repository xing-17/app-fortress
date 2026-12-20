from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaETFSharesize(TushareDeltaDataset):
    """
    Tushare ETF share and size dataset, partitioned by date

    The exchanges publish the previous trade date at about 08:30 (China time) of the next day,
    in batches, and overseas ETFs come later. A run therefore never has data for today, it needs
    `lookback_days >= 1` (the default) to reach yesterday, and the late rows of earlier days are
    picked up by the runs that follow, which rewrite the partition of their `trade_date`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_etf_sharesize"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "etf_share_size"
        paginate (Paginate):
            Pagination configuration, 5000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast share, size, nav and close to float, add `date`.

    """

    name: ClassVar[str] = "delta_etf_sharesize"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = (
        "Dataset for Tushare ETF share and size, the previous trade date is published at 08:30 of the next day."
    )
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="ETF代码",
        ),
        ColumnAnnotation(
            name="etf_name",
            description="基金名称",
        ),
        ColumnAnnotation(
            name="total_share",
            description="总份额(万份)",
        ),
        ColumnAnnotation(
            name="total_size",
            description="总规模(万元)",
        ),
        ColumnAnnotation(
            name="nav",
            description="基金份额净值(元)",
        ),
        ColumnAnnotation(
            name="close",
            description="收盘价(元)",
        ),
        ColumnAnnotation(
            name="exchange",
            description="交易所(SSE上交所 SZSE深交所 BSE北交所)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # ETF代码
        "etf_name",  # 基金名称
        "total_share",  # 总份额(万份)
        "total_size",  # 总规模(万元)
        "nav",  # 基金份额净值(元)
        "close",  # 收盘价(元)
        "exchange",  # 交易所(SSE上交所 SZSE深交所 BSE北交所)
    ]
    method: ClassVar[str] = "etf_share_size"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=5000,
        end_page=100,
    )
    # [Inherited] lookback_days: ClassVar[int] = 1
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
            cols=["total_share", "total_size", "nav", "close"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
