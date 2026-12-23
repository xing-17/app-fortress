from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset


class FullStockList(TushareDataset):
    """
    Tushare stock list dataset, partitioned by snapshotdate

    The `stock_basic` API returns one listing status a call and defaults to L, so a run without `list_status`
    asks every status in `statuses` and joins them, delisted and suspended stocks included.
    A given `list_status` is a single status. Tushare does not take `UN`, confirmed 2026-12-23.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_stock_list"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        method (str):
            Tushare API method name, fixed to "stock_basic"
        paginate (Paginate):
            Pagination configuration, 6000 rows per page and at most 10 pages
        statuses (list[str]):
            Listing statuses asked when `list_status` is not given, L, D, P and G

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch every status and concatenate them, `fields` defaults to every column of `origin`.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `list_date` and `delist_date` into dates and add `snapshotdate`.

    """

    name: ClassVar[str] = "full_stock_list"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "Dataset for Tushare stock list."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="TS股票代码"),
        ColumnAnnotation(name="symbol", description="股票代码"),
        ColumnAnnotation(name="name", description="股票简称"),
        ColumnAnnotation(name="area", description="所在地域"),
        ColumnAnnotation(name="industry", description="所属行业"),
        ColumnAnnotation(name="fullname", description="股票全称"),
        ColumnAnnotation(name="enname", description="英文全称"),
        ColumnAnnotation(name="cnspell", description="拼音缩写"),
        ColumnAnnotation(name="market", description="市场板块"),
        ColumnAnnotation(name="exchange", description="交易所代码"),
        ColumnAnnotation(name="curr_type", description="交易货币"),
        ColumnAnnotation(name="list_status", description="上市状态（L上市、D退市、P暂停上市、G过会未交易）"),
        ColumnAnnotation(name="list_date", description="上市日期"),
        ColumnAnnotation(name="delist_date", description="退市日期"),
        ColumnAnnotation(name="is_hs", description="互联互通标识（N否、H沪股通、S深股通）"),
        ColumnAnnotation(name="act_name", description="实际控制人名称"),
        ColumnAnnotation(name="act_ent_type", description="实际控制人企业性质"),
        ColumnAnnotation(name="snapshotdate", description="抓取日期"),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",
        "symbol",
        "name",
        "area",
        "industry",
        "fullname",
        "enname",
        "cnspell",
        "market",
        "exchange",
        "curr_type",
        "list_status",
        "list_date",
        "delist_date",
        "is_hs",
        "act_name",
        "act_ent_type",
    ]
    method: ClassVar[str] = "stock_basic"
    paginate: ClassVar[Paginate] = Paginate(page_size=6000, end_page=10)
    statuses: ClassVar[list[str]] = ["L", "D", "P", "G"]

    def fetch(
        self,
        params: dict | None = None,
    ) -> pl.DataFrame:
        _params: dict = dict(params or {})
        _params.setdefault("fields", ",".join(self.origin))
        if _params.get("list_status"):
            return super().fetch(_params)
        _frames: list[pl.DataFrame] = []
        for _status in self.statuses:
            _frame: pl.DataFrame = super().fetch({**_params, "list_status": _status})
            if not _frame.is_empty():
                _frames.append(_frame)
        if not _frames:
            return pl.DataFrame()
        return pl.concat(_frames, how="vertical_relaxed")

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._col_format_date_value(df, cols=["list_date", "delist_date"])
        return self._col_add_snapshotdate(df)
