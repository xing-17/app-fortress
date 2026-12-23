from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnUrbanUnemployment(AkshareDataset):
    """
    China surveyed urban unemployment rate, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_urban_unemployment"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_urban_unemployment"

    """

    name: ClassVar[str] = "macro_cn_urban_unemployment"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "城镇调查失业率（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="date",
            description="调查月份（YYYYMM）",
        ),
        ColumnAnnotation(
            name="item",
            description="失业率调查人群及指标名称",
        ),
        ColumnAnnotation(
            name="value",
            description="对应调查人群的城镇调查失业率",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["date", "item", "value"]
    method: ClassVar[str] = "macro_china_urban_unemployment"
