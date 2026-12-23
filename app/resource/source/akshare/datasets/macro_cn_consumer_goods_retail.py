from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnConsumerGoodsRetail(AkshareDataset):
    """
    China total retail sales of consumer goods, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_consumer_goods_retail"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_consumer_goods_retail"

    """

    name: ClassVar[str] = "macro_cn_consumer_goods_retail"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "社会消费品零售总额（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="当月",
            description="社会消费品零售总额当月金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="同比增长",
            description="社会消费品零售总额当月同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="环比增长",
            description="社会消费品零售总额当月环比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计",
            description="社会消费品零售总额累计金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="累计-同比增长",
            description="社会消费品零售总额累计同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "当月", "同比增长", "环比增长", "累计", "累计-同比增长"]
    method: ClassVar[str] = "macro_china_consumer_goods_retail"
