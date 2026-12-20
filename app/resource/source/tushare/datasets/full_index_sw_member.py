from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset


class FullIndexSWMember(TushareDataset):
    """
    Tushare SW (申万) industry member dataset, partitioned by snapshotdate

    Tushare returns only the current members by default and only the removed ones with `is_new=N`,
    so `fetch` calls both and concatenates them, which gives every member with its in and out dates.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_index_sw_member"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        method (str):
            Tushare API method name, fixed to "index_member_all"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page (the API maximum) and at most 100 pages
        is_new_flags (list[str]):
            Values of `is_new` fetched one by one, fixed to ["Y", "N"]

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch the current and the removed members and concatenate them,
            `ts_code` and `is_new` are not accepted as every stock and both flags are fetched.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `in_date` and `out_date` into dates and add `snapshotdate`.

    """

    name: ClassVar[str] = "full_index_sw_member"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "Dataset for Tushare SW industry members, including the removed ones."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="l1_code",
            description="一级行业代码",
        ),
        ColumnAnnotation(
            name="l1_name",
            description="一级行业名称",
        ),
        ColumnAnnotation(
            name="l2_code",
            description="二级行业代码",
        ),
        ColumnAnnotation(
            name="l2_name",
            description="二级行业名称",
        ),
        ColumnAnnotation(
            name="l3_code",
            description="三级行业代码",
        ),
        ColumnAnnotation(
            name="l3_name",
            description="三级行业名称",
        ),
        ColumnAnnotation(
            name="ts_code",
            description="成分股票代码",
        ),
        ColumnAnnotation(
            name="name",
            description="成分股票名称",
        ),
        ColumnAnnotation(
            name="in_date",
            description="纳入日期",
        ),
        ColumnAnnotation(
            name="out_date",
            description="剔除日期",
        ),
        ColumnAnnotation(
            name="is_new",
            description="是否最新(Y是 N否)",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，即抓取当天的日期",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "l1_code",  # 一级行业代码
        "l1_name",  # 一级行业名称
        "l2_code",  # 二级行业代码
        "l2_name",  # 二级行业名称
        "l3_code",  # 三级行业代码
        "l3_name",  # 三级行业名称
        "ts_code",  # 成分股票代码
        "name",  # 成分股票名称
        "in_date",  # 纳入日期(格式：YYYYMMDD)
        "out_date",  # 剔除日期(格式：YYYYMMDD)
        "is_new",  # 是否最新(Y是 N否)
        # No snapshotdate in the original Tushare API response
    ]
    method: ClassVar[str] = "index_member_all"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=2000,
        end_page=100,
    )
    is_new_flags: ClassVar[list[str]] = ["Y", "N"]
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        for _key in ("ts_code", "is_new"):
            if _key in (params or {}):
                _msg: str = f"Param '{_key}' is not accepted, every stock of both is_new flags is fetched."
                raise ValueError(_msg)
        _params: dict = dict(params or {})
        _params.setdefault("fields", ",".join(self.origin))

        _frames: list[pl.DataFrame] = []
        for _flag in self.is_new_flags:
            _frame: pl.DataFrame = super().fetch({**_params, "is_new": _flag})
            self.log_stream.info(f"Fetch is_new={_flag} row={_frame.height}")
            if not _frame.is_empty():
                _frames.append(_frame)
        if not _frames:
            return pl.DataFrame()
        return pl.concat(_frames, how="vertical_relaxed")

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        # `out_date` is null everywhere of the current members and comes back untyped
        df: pl.DataFrame = df.with_columns(
            [pl.col(_col).cast(pl.String) for _col in ("in_date", "out_date") if _col in df.columns]
        )
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["in_date", "out_date"],
        )
        df: pl.DataFrame = self._col_add_snapshotdate(df)
        return df
