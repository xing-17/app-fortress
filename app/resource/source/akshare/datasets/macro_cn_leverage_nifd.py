from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnLeverageNifd(AkshareDataset):
    """
    China macro leverage ratio (NIFD), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_leverage_nifd"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_leverage_nifd"

    """

    name: ClassVar[str] = "macro_cn_leverage_nifd"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "中国宏观杠杆率（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="年份",
            description="杠杆率统计期（年-月）",
        ),
        ColumnAnnotation(
            name="居民部门",
            description="居民部门杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="非金融企业部门",
            description="非金融企业部门杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="政府部门",
            description="政府部门杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="中央政府",
            description="中央政府杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="地方政府",
            description="地方政府杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="实体经济部门",
            description="实体经济部门杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="金融部门资产方",
            description="金融部门资产方杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="金融部门负债方",
            description="金融部门负债方杠杆率",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "年份",
        "居民部门",
        "非金融企业部门",
        "政府部门",
        "中央政府",
        "地方政府",
        "实体经济部门",
        "金融部门资产方",
        "金融部门负债方",
    ]
    method: ClassVar[str] = "macro_china_leverage_nifd"
