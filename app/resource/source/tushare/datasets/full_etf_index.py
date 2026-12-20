from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset


class FullETFIndex(TushareDataset):
    """
    Tushare ETF benchmark index dataset, partitioned by snapshotdate

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_etf_index"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        method (str):
            Tushare API method name, fixed to "etf_index"
        paginate (Paginate):
            Pagination configuration, 5000 rows per page and at most 10 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `pub_date` and `base_date` into dates, cast `bp` to float and add `snapshotdate`.

    """

    name: ClassVar[str] = "full_etf_index"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "Dataset for Tushare ETF benchmark index list."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="指数代码",
        ),
        ColumnAnnotation(
            name="indx_name",
            description="指数全称",
        ),
        ColumnAnnotation(
            name="indx_csname",
            description="指数简称",
        ),
        ColumnAnnotation(
            name="pub_party_name",
            description="指数发布机构",
        ),
        ColumnAnnotation(
            name="pub_date",
            description="指数发布日期",
        ),
        ColumnAnnotation(
            name="base_date",
            description="指数基日",
        ),
        ColumnAnnotation(
            name="bp",
            description="指数基点(点)",
        ),
        ColumnAnnotation(
            name="adj_circle",
            description="指数成份证券调整周期",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，即抓取当天的日期",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # 指数代码
        "indx_name",  # 指数全称
        "indx_csname",  # 指数简称
        "pub_party_name",  # 指数发布机构
        "pub_date",  # 指数发布日期(格式：YYYYMMDD)
        "base_date",  # 指数基日(格式：YYYYMMDD)
        "bp",  # 指数基点(点)
        "adj_circle",  # 指数成份证券调整周期
        # No snapshotdate in the original Tushare API response
    ]
    method: ClassVar[str] = "etf_index"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=5000,
        end_page=10,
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
            cols=["pub_date", "base_date"],
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=["bp"],
        )
        df: pl.DataFrame = self._col_add_snapshotdate(df)
        return df
