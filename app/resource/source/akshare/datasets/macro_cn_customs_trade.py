from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnCustomsTrade(AkshareDataset):
    """海关进出口增减情况，按采集日保存上游返回的完整历史快照。"""

    name: ClassVar[str] = "macro_cn_customs_trade"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "海关进出口增减情况（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="当月出口额-金额",
            description="当月出口额",
            unit="千美元",
        ),
        ColumnAnnotation(
            name="当月出口额-同比增长",
            description="当月出口额的同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="当月出口额-环比增长",
            description="当月出口额的环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="当月进口额-金额",
            description="当月进口额",
            unit="千美元",
        ),
        ColumnAnnotation(
            name="当月进口额-同比增长",
            description="当月进口额的同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="当月进口额-环比增长",
            description="当月进口额的环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计出口额-金额",
            description="累计出口额",
            unit="千美元",
        ),
        ColumnAnnotation(
            name="累计出口额-同比增长",
            description="累计出口额的同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计进口额-金额",
            description="累计进口额",
            unit="千美元",
        ),
        ColumnAnnotation(
            name="累计进口额-同比增长",
            description="累计进口额的同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "当月出口额-金额",
        "当月出口额-同比增长",
        "当月出口额-环比增长",
        "当月进口额-金额",
        "当月进口额-同比增长",
        "当月进口额-环比增长",
        "累计出口额-金额",
        "累计出口额-同比增长",
        "累计进口额-金额",
        "累计进口额-同比增长",
    ]
    method: ClassVar[str] = "macro_china_customs_trade"
