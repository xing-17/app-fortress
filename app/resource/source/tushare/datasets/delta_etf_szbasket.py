from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaETFSzbasket(TushareDeltaDataset):
    """
    Tushare SZSE ETF basket (PCF) dataset, partitioned by date

    The creation and redemption list of every SZSE ETF, one row per constituent per ETF per trade date.
    It is disclosed before the market opens, Tushare does not document the exact time.
    The SSE counterpart is `delta_etf_shbasket`, its cash substitute columns differ.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_etf_szbasket"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "etf_sz_cons"
        paginate (Paginate):
            Pagination configuration, 3000 rows per page (the API maximum) and at most 300 pages
        rate_per_minute (int):
            API calls a minute of all threads together, 400 stays under the 500 of 10000 points or more
        max_workers (int):
            Threads that fetch the ETFs, 4

    A trade date is about 84000 rows, close to the offset limit of 100000 of Tushare,
    so `code_list` is the SZSE ETFs of `etf_basic`, delisted ones included, one call per ETF.

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates, turn the "-" of the rate and amount columns into null, cast them to float and add `date`.

    """

    name: ClassVar[str] = "delta_etf_szbasket"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare SZSE ETF basket (PCF) constituents, disclosed before the open."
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
            name="con_code",
            description="成分代码",
        ),
        ColumnAnnotation(
            name="con_name",
            description="成分名称",
        ),
        ColumnAnnotation(
            name="qty",
            description="股票数量(股)",
        ),
        ColumnAnnotation(
            name="sub_flag",
            description="现金替代标志(允许 必须)",
        ),
        ColumnAnnotation(
            name="cpr",
            description="申购现金替代保证金率(%)，不适用时为空",
        ),
        ColumnAnnotation(
            name="rdr",
            description="赎回现金替代保证金率(%)，不适用时为空",
        ),
        ColumnAnnotation(
            name="sub_cc",
            description="申购替代金额(人民币元)，不适用时为空",
        ),
        ColumnAnnotation(
            name="red_cc",
            description="赎回替代金额(人民币元)，不适用时为空",
        ),
        ColumnAnnotation(
            name="exchange",
            description="成分所在交易所(HK港交所 SH上交所 SZ深交所 OTH其他 BJ北交所 IB银行间 SGEX上海黄金交易所)",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "ts_code",  # ETF代码
        "con_code",  # 成分代码
        "con_name",  # 成分名称
        "qty",  # 股票数量(股)
        "sub_flag",  # 现金替代标志(允许 必须)
        "cpr",  # 申购现金替代保证金率(%)
        "rdr",  # 赎回现金替代保证金率(%)
        "sub_cc",  # 申购替代金额(人民币元)
        "red_cc",  # 赎回替代金额(人民币元)
        "exchange",  # 成分所在交易所
    ]
    method: ClassVar[str] = "etf_sz_cons"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=3000,
        end_page=300,
    )
    rate_per_minute: ClassVar[int | None] = 400
    max_workers: ClassVar[int] = 4
    code_list: ClassVar[tuple[str, dict[str, str]] | None] = ("etf_basic", {"exchange": "SZ"})
    trading_days_only: ClassVar[bool] = True
    # [Inherited] lookback_days: ClassVar[int] = 0
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] retry: ClassVar[Retry]

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["trade_date"],
        )
        df: pl.DataFrame = self._col_dash_to_null(
            df,
            cols=["cpr", "rdr", "sub_cc", "red_cc"],
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=["cpr", "rdr", "sub_cc", "red_cc"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
