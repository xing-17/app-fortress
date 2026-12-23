from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnPmi(AkshareDataset):
    """
    China purchasing managers index (PMI), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_pmi"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_pmi"

    """

    name: ClassVar[str] = "macro_cn_pmi"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "采购经理人指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="制造业-指数",
            description="制造业采购经理指数（50 为荣枯线）",
        ),
        ColumnAnnotation(
            name="制造业-同比增长",
            description="制造业指数同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="非制造业-指数",
            description="非制造业商务活动指数（50 为荣枯线）",
        ),
        ColumnAnnotation(
            name="非制造业-同比增长",
            description="非制造业指数同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "制造业-指数", "制造业-同比增长", "非制造业-指数", "非制造业-同比增长"]
    method: ClassVar[str] = "macro_china_pmi"
