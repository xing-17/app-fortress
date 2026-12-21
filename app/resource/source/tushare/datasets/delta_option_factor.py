from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaOptionFactor(TushareDeltaDataset):
    """
    Tushare SSE and SZSE options risk indicator dataset, partitioned by date

    The Greeks the exchanges publish per contract and trade date, about 1400 rows a trade date.
    There is no implied volatility among them, it has to be solved from `delta_option_dayline`.
    The API needs 6000 points and has data since 2025-02.
    Its `trade_date` param does not filter, so each day is fetched with `start_date` = `end_date` = that day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_option_factor"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "opt_factor"
        paginate (Paginate):
            Pagination configuration, 6000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates and cast the Greeks to float, add `date`.

    """

    name: ClassVar[str] = "delta_option_factor"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = (
        "Dataset for Tushare SSE and SZSE options risk indicators (Delta, Gamma, Theta, Vega, Rho)."
    )
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="合约代码",
        ),
        ColumnAnnotation(
            name="trade_date",
            description="交易日期",
        ),
        ColumnAnnotation(
            name="contract_name",
            description="合约简称",
        ),
        ColumnAnnotation(
            name="contract_id",
            description="交易所合约编码",
        ),
        ColumnAnnotation(
            name="symbol",
            description="交易代码",
        ),
        ColumnAnnotation(
            name="call_put",
            description="期权类型(认购 认沽)",
        ),
        ColumnAnnotation(
            name="delta",
            description="Delta，标的价格变动对期权价格的影响",
        ),
        ColumnAnnotation(
            name="gamma",
            description="Gamma，标的价格变动对Delta的变化率",
        ),
        ColumnAnnotation(
            name="theta",
            description="Theta，时间流逝对期权价格的影响",
        ),
        ColumnAnnotation(
            name="vega",
            description="Vega，隐含波动率变动对期权价格的影响",
        ),
        ColumnAnnotation(
            name="rho",
            description="Rho，无风险利率变动对期权价格的影响",
        ),
        ColumnAnnotation(
            name="date",
            description="数据日期，即交易日期(trade_date)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # 合约代码
        "trade_date",  # 交易日期(格式：YYYYMMDD)
        "contract_name",  # 合约简称
        "contract_id",  # 交易所合约编码
        "symbol",  # 交易代码
        "call_put",  # 期权类型
        "delta",  # Delta
        "gamma",  # Gamma
        "theta",  # Theta
        "vega",  # Vega
        "rho",  # Rho
    ]
    method: ClassVar[str] = "opt_factor"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=6000,
        end_page=100,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    # The API ignores `trade_date`, so a single day is asked as a one-day `start_date` .. `end_date` window
    def _fetch_once(
        self,
        params: dict,
    ) -> pl.DataFrame:
        params = params.copy()
        day = params.pop("trade_date", None)

        # tushare backend has bug where `trade_date` is ignored,
        # so we set `start_date` and `end_date` explicitly

        if day:
            params["start_date"] = day
            params["end_date"] = day

        return super()._fetch_once(params)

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
            cols=["delta", "gamma", "theta", "vega", "rho"],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
