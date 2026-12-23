from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnPpi(AkshareDataset):
    """
    China producer price index (PPI), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_ppi"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_ppi"

    """

    name: ClassVar[str] = "macro_cn_ppi"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "工业品出厂价格指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="当月",
            description="工业生产者出厂价格当月指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="当月同比增长",
            description="工业品出厂价格指数当月同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计",
            description="工业生产者出厂价格累计指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "当月", "当月同比增长", "累计"]
    method: ClassVar[str] = "macro_china_ppi"
