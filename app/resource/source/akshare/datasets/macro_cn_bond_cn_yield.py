from __future__ import annotations

from datetime import date, timedelta
from typing import ClassVar

import polars as pl

from app.internal.util.clock import IClock
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnBondCnYield(AkshareDataset):
    """
    ChinaBond yield curves, partitioned by observation date.

    Fetch the last seven calendar days (Asia/Shanghai) by default, or supply both
    `start_date` and `end_date` (YYYY-MM-DD or YYYYMMDD, inclusive, less than a year apart).

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_bond_cn_yield"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            AKShare function called by `fetch()`, fixed to "bond_china_yield"

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch the yield curves of the date range, `params` is empty or has `start_date` and `end_date`.
            An empty range or a date outside the range raises ValueError.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Add the `date` partition column (YYYY-MM-DD) from `日期`.

    """

    name: ClassVar[str] = "macro_cn_bond_cn_yield"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "中债国债及其他债券收益率曲线（AKShare，按日期覆盖）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="曲线名称",
            description="中债收益率曲线名称",
        ),
        ColumnAnnotation(
            name="日期",
            description="收益率曲线日期",
        ),
        ColumnAnnotation(
            name="3月",
            description="3月期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="6月",
            description="6月期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="1年",
            description="1年期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="3年",
            description="3年期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="5年",
            description="5年期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="7年",
            description="7年期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="10年",
            description="10年期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="30年",
            description="30年期收益率",
            unit="%",
        ),
        ColumnAnnotation(
            name="date",
            description="收益率曲线日期（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["曲线名称", "日期", "3月", "6月", "1年", "3年", "5年", "7年", "10年", "30年"]
    method: ClassVar[str] = "bond_china_yield"

    def fetch(self, params: dict | None = None) -> pl.DataFrame:
        import akshare as ak

        if params:
            if set(params) != {"start_date", "end_date"}:
                raise ValueError("Expected both start_date and end_date")
            start, end = (self._to_day(key, params[key]) for key in ("start_date", "end_date"))
        else:
            end = date.fromisoformat(IClock.current_snapshotdate("Asia/Shanghai"))
            start = end - timedelta(days=6)
        if not 0 <= (end - start).days < 365:
            raise ValueError("Expected an ordered range of at most 365 calendar days")
        raw = ak.bond_china_yield(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
        if raw.empty:
            raise ValueError("bond_china_yield returned an empty range")
        frame = pl.from_pandas(raw[self.origin]).cast({"日期": pl.Date, **{col: pl.Float64 for col in self.origin[2:]}})
        if frame["日期"].null_count() or not frame["日期"].is_between(start, end).all():
            raise ValueError("Unexpected ChinaBond observation date")
        return frame

    @staticmethod
    def _to_day(key: str, value: object) -> date:
        # AKShare takes YYYYMMDD, callers may also pass YYYY-MM-DD.
        try:
            if not isinstance(value, str):
                raise ValueError(value)
            return date.fromisoformat(value)
        except ValueError as e:
            raise ValueError(f"Param '{key}' must be YYYY-MM-DD or YYYYMMDD, got {value!r}") from e

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return df.with_columns(pl.col("日期").dt.to_string("%Y-%m-%d").alias("date"))
