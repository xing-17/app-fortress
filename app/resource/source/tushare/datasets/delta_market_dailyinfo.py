from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaMarketDailyinfo(TushareDeltaDataset):
    """
    Tushare SSE and SZSE market trading statistics dataset, partitioned by date

    One row per market segment of a trade date (main board, STAR, ChiNext, ETF, LOF, bonds ...),
    so one call returns every segment of both exchanges. `tr` is empty for SZSE.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_market_dailyinfo"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "daily_info"
        paginate (Paginate):
            Pagination configuration, 4000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast shares, values, amount, volume and ratios to float, add `date`.

    """

    name: ClassVar[str] = "delta_market_dailyinfo"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare SSE and SZSE daily trading statistics by market segment."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="市场代码",
        ),
        ColumnAnnotation(
            name="ts_name",
            description="市场名称",
        ),
        ColumnAnnotation(
            name="com_count",
            description="挂牌数",
        ),
        ColumnAnnotation(
            name="total_share",
            description="总股本(亿股)",
        ),
        ColumnAnnotation(
            name="float_share",
            description="流通股本(亿股)",
        ),
        ColumnAnnotation(
            name="total_mv",
            description="总市值(亿元)",
        ),
        ColumnAnnotation(
            name="float_mv",
            description="流通市值(亿元)",
        ),
        ColumnAnnotation(
            name="amount",
            description="交易金额(亿元)",
        ),
        ColumnAnnotation(
            name="vol",
            description="成交量(亿股)",
        ),
        ColumnAnnotation(
            name="trans_count",
            description="成交笔数(万笔)",
        ),
        ColumnAnnotation(
            name="pe",
            description="平均市盈率",
        ),
        ColumnAnnotation(
            name="tr",
            description="换手率(%)，深交所暂无此列",
        ),
        ColumnAnnotation(
            name="exchange",
            description="交易所(SH上交所 SZ深交所)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # 市场代码
        "ts_name",  # 市场名称
        "com_count",  # 挂牌数
        "total_share",  # 总股本(亿股)
        "float_share",  # 流通股本(亿股)
        "total_mv",  # 总市值(亿元)
        "float_mv",  # 流通市值(亿元)
        "amount",  # 交易金额(亿元)
        "vol",  # 成交量(亿股)
        "trans_count",  # 成交笔数(万笔)
        "pe",  # 平均市盈率
        "tr",  # 换手率(%)
        "exchange",  # 交易所(SH上交所 SZ深交所)
    ]
    method: ClassVar[str] = "daily_info"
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
                "total_share",
                "float_share",
                "total_mv",
                "float_mv",
                "amount",
                "vol",
                "trans_count",
                "pe",
                "tr",
            ],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
