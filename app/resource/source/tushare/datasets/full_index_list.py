from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset


class FullIndexList(TushareDataset):
    """
    Tushare index list dataset, partitioned by snapshotdate

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_index_list"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        method (str):
            Tushare API method name, fixed to "index_basic"
        paginate (Paginate):
            Pagination configuration, 8000 rows per page and at most 10 pages
        markets (list[str]):
            Markets fetched one by one when `market` is not given, as Tushare defaults to SSE only

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch every market of `markets` and concatenate them, unless `market` is given.
            `fields` defaults to every column of `origin`, Tushare leaves some columns out otherwise.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `base_date`, `list_date` and `exp_date` into dates, cast `base_point` to float
            and add `snapshotdate`.

    """

    name: ClassVar[str] = "full_index_list"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "Dataset for Tushare index list."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="ts_code",
            description="TS指数代码",
        ),
        ColumnAnnotation(
            name="name",
            description="指数简称",
        ),
        ColumnAnnotation(
            name="fullname",
            description="指数全称",
        ),
        ColumnAnnotation(
            name="market",
            description="市场(MSCI CSI中证 SSE上交所 SZSE深交所 CICC中金所 SW申万 OTH其他)",
        ),
        ColumnAnnotation(
            name="publisher",
            description="发布方",
        ),
        ColumnAnnotation(
            name="index_type",
            description="指数风格",
        ),
        ColumnAnnotation(
            name="category",
            description="指数类别",
        ),
        ColumnAnnotation(
            name="base_date",
            description="基期",
        ),
        ColumnAnnotation(
            name="base_point",
            description="基点",
        ),
        ColumnAnnotation(
            name="list_date",
            description="发布日期",
        ),
        ColumnAnnotation(
            name="weight_rule",
            description="加权方式",
        ),
        ColumnAnnotation(
            name="desc",
            description="描述",
        ),
        ColumnAnnotation(
            name="exp_date",
            description="终止日期",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，即抓取当天的日期",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",  # TS指数代码
        "name",  # 指数简称
        "fullname",  # 指数全称
        "market",  # 市场
        "publisher",  # 发布方
        "index_type",  # 指数风格
        "category",  # 指数类别
        "base_date",  # 基期(格式：YYYYMMDD)
        "base_point",  # 基点
        "list_date",  # 发布日期(格式：YYYYMMDD)
        "weight_rule",  # 加权方式
        "desc",  # 描述
        "exp_date",  # 终止日期(格式：YYYYMMDD)
        # No snapshotdate in the original Tushare API response
    ]
    method: ClassVar[str] = "index_basic"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=8000,
        end_page=10,
    )
    markets: ClassVar[list[str]] = ["MSCI", "CSI", "SSE", "SZSE", "CICC", "SW", "OTH"]
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        _params: dict = dict(params or {})
        _params.setdefault("fields", ",".join(self.origin))
        if _params.get("market"):
            return super().fetch(_params)
        _frames: list[pl.DataFrame] = []
        for _market in self.markets:
            _frame: pl.DataFrame = super().fetch({**_params, "market": _market})
            if not _frame.is_empty():
                _frames.append(_frame)
        if not _frames:
            return pl.DataFrame()
        return pl.concat(_frames, how="vertical_relaxed")

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["base_date", "list_date", "exp_date"],
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=["base_point"],
        )
        df: pl.DataFrame = self._col_add_snapshotdate(df)
        return df
