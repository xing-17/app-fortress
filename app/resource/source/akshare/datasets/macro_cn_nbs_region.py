from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnNbsRegion(AkshareDataset):
    """
    NBS provincial quarterly cumulative GDP, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_nbs_region"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_nbs_region"

    """

    name: ClassVar[str] = "macro_cn_nbs_region"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "国家统计局分省季度地区生产总值累计值（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="region",
            description="国家统计局地区名称",
        ),
        ColumnAnnotation(
            name="period",
            description="地区生产总值所属季度",
        ),
        ColumnAnnotation(
            name="value",
            description="年初至报告季度末的地区生产总值",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="indicator",
            description="统计指标名称及计量单位",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["region", "period", "value", "indicator"]
    method: ClassVar[str] = "macro_china_nbs_region"
