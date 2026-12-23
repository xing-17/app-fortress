from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnRmbDepositThs(AkshareDataset):
    """
    China RMB deposit balance (THS), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_rmb_deposit_ths"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_rmb_deposit_ths"

    """

    name: ClassVar[str] = "macro_cn_rmb_deposit_ths"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "人民币存款余额（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="新增存款-数量",
            description="报告月存款余额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="新增存款-同比",
            description="报告月存款同比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增存款-环比",
            description="报告月存款环比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增企业存款-数量",
            description="报告月企业存款余额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="新增企业存款-同比",
            description="报告月企业存款同比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增企业存款-环比",
            description="报告月企业存款环比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增储蓄存款-数量",
            description="报告月储蓄存款余额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="新增储蓄存款-同比",
            description="报告月储蓄存款同比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增储蓄存款-环比",
            description="报告月储蓄存款环比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增其他存款-数量",
            description="报告月其他存款余额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="新增其他存款-同比",
            description="报告月其他存款同比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增其他存款-环比",
            description="报告月其他存款环比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "新增存款-数量",
        "新增存款-同比",
        "新增存款-环比",
        "新增企业存款-数量",
        "新增企业存款-同比",
        "新增企业存款-环比",
        "新增储蓄存款-数量",
        "新增储蓄存款-同比",
        "新增储蓄存款-环比",
        "新增其他存款-数量",
        "新增其他存款-同比",
        "新增其他存款-环比",
    ]
    method: ClassVar[str] = "macro_china_rmb_deposit_ths"
