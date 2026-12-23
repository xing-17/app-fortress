from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnInternationalTourismFx(AkshareDataset):
    """
    China international tourism foreign exchange income by component, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_international_tourism_fx"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_international_tourism_fx"

    """

    name: ClassVar[str] = "macro_cn_international_tourism_fx"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "国际旅游外汇收入构成（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计年度",
            description="旅游收入所属年度",
        ),
        ColumnAnnotation(
            name="指标",
            description="国际旅游外汇收入分类项目",
        ),
        ColumnAnnotation(
            name="数量",
            description="该项目的旅游外汇收入",
            unit="百万美元",
        ),
        ColumnAnnotation(
            name="比重",
            description="该项目占旅游外汇总收入的比例",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["统计年度", "指标", "数量", "比重"]
    method: ClassVar[str] = "macro_china_international_tourism_fx"
