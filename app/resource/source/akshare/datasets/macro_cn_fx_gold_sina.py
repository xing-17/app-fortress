from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnFxGoldSina(AkshareDataset):
    """
    PBOC gold and foreign exchange reserves (Sina), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_fx_gold_sina"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_fx_gold_sina"

    """

    name: ClassVar[str] = "macro_cn_fx_gold_sina"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "央行黄金和外汇储备（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计时间",
            description="指标所属统计期",
        ),
        ColumnAnnotation(
            name="黄金储备",
            description="期末黄金储备",
            unit="万盎司",
        ),
        ColumnAnnotation(
            name="国家外汇储备",
            description="期末国家外汇储备",
            unit="亿美元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["统计时间", "黄金储备", "国家外汇储备"]
    method: ClassVar[str] = "macro_china_fx_gold_sina"
