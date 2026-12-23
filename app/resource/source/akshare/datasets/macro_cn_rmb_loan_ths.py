from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnRmbLoanThs(AkshareDataset):
    """
    China new RMB loans (THS), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_rmb_loan_ths"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_rmb_loan_ths"

    """

    name: ClassVar[str] = "macro_cn_rmb_loan_ths"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "新增人民币贷款（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="新增人民币贷款-总额",
            description="报告月新增人民币贷款总额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="新增人民币贷款-同比",
            description="报告月新增人民币贷款同比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="新增人民币贷款-环比",
            description="报告月新增人民币贷款环比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计人民币贷款-总额",
            description="报告月累计人民币贷款总额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="累计人民币贷款-同比",
            description="报告月累计人民币贷款同比（含百分号的原始文本）",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "新增人民币贷款-总额",
        "新增人民币贷款-同比",
        "新增人民币贷款-环比",
        "累计人民币贷款-总额",
        "累计人民币贷款-同比",
    ]
    method: ClassVar[str] = "macro_china_rmb_loan_ths"
