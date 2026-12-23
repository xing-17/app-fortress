from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnAiCx(AkshareDataset):
    """
    Caixin AI strategy index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_ai_cx"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_ai_cx"

    """

    name: ClassVar[str] = "macro_cn_ai_cx"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "AI策略指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="AI策略指数",
            description="AI策略指数本期观测值",
        ),
        ColumnAnnotation(
            name="变化幅度",
            description="AI策略指数相对上一交易日的涨跌幅，首日为空",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["日期", "AI策略指数", "变化幅度"]
    method: ClassVar[str] = "macro_china_ai_cx"
