from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnNeawCx(AkshareDataset):
    """
    Caixin new economy industries average entry wage, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_neaw_cx"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_neaw_cx"

    """

    name: ClassVar[str] = "macro_cn_neaw_cx"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "新经济行业入职平均工资水平（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="新经济行业入职平均工资水平",
            description="新经济行业入职平均工资水平本期观测值",
        ),
        ColumnAnnotation(
            name="变化值",
            description="新经济行业入职平均工资水平与上期的差值，首期为空",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["日期", "新经济行业入职平均工资水平", "变化值"]
    method: ClassVar[str] = "macro_china_neaw_cx"
