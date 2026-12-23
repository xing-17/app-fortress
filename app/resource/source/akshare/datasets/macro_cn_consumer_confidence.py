from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnConsumerConfidence(AkshareDataset):
    """
    China consumer confidence index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_consumer_confidence"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_consumer_confidence"

    """

    name: ClassVar[str] = "macro_cn_consumer_confidence"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "消费者信心指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="消费者信心指数-指数值",
            description="消费者信心指数当期值",
        ),
        ColumnAnnotation(
            name="消费者信心指数-同比增长",
            description="消费者信心指数同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="消费者信心指数-环比增长",
            description="消费者信心指数环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="消费者满意指数-指数值",
            description="消费者满意指数当期值",
        ),
        ColumnAnnotation(
            name="消费者满意指数-同比增长",
            description="消费者满意指数同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="消费者满意指数-环比增长",
            description="消费者满意指数环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="消费者预期指数-指数值",
            description="消费者预期指数当期值",
        ),
        ColumnAnnotation(
            name="消费者预期指数-同比增长",
            description="消费者预期指数同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="消费者预期指数-环比增长",
            description="消费者预期指数环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "消费者信心指数-指数值",
        "消费者信心指数-同比增长",
        "消费者信心指数-环比增长",
        "消费者满意指数-指数值",
        "消费者满意指数-同比增长",
        "消费者满意指数-环比增长",
        "消费者预期指数-指数值",
        "消费者预期指数-同比增长",
        "消费者预期指数-环比增长",
    ]
    method: ClassVar[str] = "macro_china_consumer_confidence"
