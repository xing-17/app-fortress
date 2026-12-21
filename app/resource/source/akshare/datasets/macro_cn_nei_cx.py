from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnNeiCx(AkshareDataset):
    """中国新经济指数，按采集日保存上游返回的完整历史快照。"""

    name: ClassVar[str] = "macro_cn_nei_cx"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "中国新经济指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="中国新经济指数",
            description="中国新经济指数本期观测值",
        ),
        ColumnAnnotation(
            name="变化值",
            description="中国新经济指数与上期的差值，首期为空",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["日期", "中国新经济指数", "变化值"]
    method: ClassVar[str] = "macro_china_nei_cx"
