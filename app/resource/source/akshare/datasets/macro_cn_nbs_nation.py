from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnNbsNation(AkshareDataset):
    """
    NBS annual total population and composition, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_nbs_nation"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_nbs_nation"

    """

    name: ClassVar[str] = "macro_cn_nbs_nation"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "国家统计局年度总人口及构成（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="indicator",
            description="统计指标名称及计量单位",
        ),
        ColumnAnnotation(
            name="period",
            description="人口统计年度",
        ),
        ColumnAnnotation(
            name="value",
            description="对应人口指标的年度人数",
            unit="万人",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["indicator", "period", "value"]
    method: ClassVar[str] = "macro_china_nbs_nation"
