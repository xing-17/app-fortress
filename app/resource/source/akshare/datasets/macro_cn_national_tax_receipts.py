from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnNationalTaxReceipts(AkshareDataset):
    """
    China national tax receipts, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_national_tax_receipts"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_national_tax_receipts"

    """

    name: ClassVar[str] = "macro_cn_national_tax_receipts"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "全国税收收入（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="季度",
            description="统计季度或年初至报告期末的累计季度范围",
        ),
        ColumnAnnotation(
            name="税收收入合计",
            description="全国累计税收收入",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="较上年同期",
            description="累计税收收入同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="季度环比",
            description="税收收入季度环比变动比例（小数）",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["季度", "税收收入合计", "较上年同期", "季度环比"]
    method: ClassVar[str] = "macro_china_national_tax_receipts"
