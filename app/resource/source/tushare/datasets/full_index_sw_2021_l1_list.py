from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset


class FullIndexSW2021L1List(TushareDataset):
    """
    Tushare SW (申万) 2021 level 1 industry list dataset, partitioned by snapshotdate

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_index_sw_2021_l1_list"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        method (str):
            Tushare API method name, fixed to "index_classify"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page and at most 10 pages, a level has 346 rows at most
        fixed_params (dict[str, str]):
            Params always sent to Tushare, fixed to `level=L1` and `src=SW2021`. They win over the given params.

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch the industries of the fixed level, `fields` defaults to every column of `origin`,
            Tushare leaves `src` out otherwise.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Add `snapshotdate`.

    """

    name: ClassVar[str] = "full_index_sw_2021_l1_list"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "Dataset for Tushare SW 2021 level 1 industry list."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="index_code",
            description="指数代码",
        ),
        ColumnAnnotation(
            name="industry_name",
            description="行业名称",
        ),
        ColumnAnnotation(
            name="parent_code",
            description="父级代码(一级为0)",
        ),
        ColumnAnnotation(
            name="level",
            description="行业层级(L1/L2/L3)",
        ),
        ColumnAnnotation(
            name="industry_code",
            description="行业代码",
        ),
        ColumnAnnotation(
            name="is_pub",
            description="是否发布了指数",
        ),
        ColumnAnnotation(
            name="src",
            description="行业分类来源(SW2021申万2021年版本)",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，即抓取当天的日期",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "index_code",  # 指数代码
        "industry_name",  # 行业名称
        "parent_code",  # 父级代码(一级为0)
        "level",  # 行业层级(L1/L2/L3)
        "industry_code",  # 行业代码
        "is_pub",  # 是否发布了指数
        "src",  # 行业分类来源
        # No snapshotdate in the original Tushare API response
    ]
    method: ClassVar[str] = "index_classify"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=2000,
        end_page=10,
    )
    fixed_params: ClassVar[dict[str, str]] = {"level": "L1", "src": "SW2021"}
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        _params: dict = dict(params or {})
        _params.setdefault("fields", ",".join(self.origin))
        return super().fetch({**_params, **self.fixed_params})

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_add_snapshotdate(df)
        return df
