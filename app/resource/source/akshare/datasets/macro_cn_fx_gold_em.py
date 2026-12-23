from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnFxGoldEm(AkshareDataset):
    """
    China gold and foreign exchange reserves (Eastmoney), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_fx_gold_em"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_fx_gold_em"

    """

    name: ClassVar[str] = "macro_cn_fx_gold_em"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "黄金与外汇储备（东方财富）（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="黄金储备-数值",
            description="期末黄金储备金额",
            unit="亿美元",
        ),
        ColumnAnnotation(
            name="黄金储备-同比",
            description="期末黄金储备同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="黄金储备-环比",
            description="期末黄金储备环比",
            unit="%",
        ),
        ColumnAnnotation(
            name="国家外汇储备-数值",
            description="期末国家外汇储备金额",
            unit="亿美元",
        ),
        ColumnAnnotation(
            name="国家外汇储备-同比",
            description="期末国家外汇储备同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="国家外汇储备-环比",
            description="期末国家外汇储备环比",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "黄金储备-数值",
        "黄金储备-同比",
        "黄金储备-环比",
        "国家外汇储备-数值",
        "国家外汇储备-同比",
        "国家外汇储备-环比",
    ]
    method: ClassVar[str] = "macro_china_fx_gold_em"
