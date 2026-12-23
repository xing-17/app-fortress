from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnIndustrialValueAdded(AkshareDataset):
    """
    China industrial value added growth, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_industrial_value_added"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_industrial_value_added"

    """

    name: ClassVar[str] = "macro_cn_industrial_value_added"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "工业增加值增速（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="同比增长",
            description="当月工业增加值同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计增长",
            description="年初至当月累计工业增加值同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="发布时间",
            description="上游标注的发布时间，可能为统计月首日，未经实际发布日期校验",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "同比增长", "累计增长", "发布时间"]
    method: ClassVar[str] = "macro_china_industrial_value_added"
