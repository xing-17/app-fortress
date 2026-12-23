from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnStockFinancingThs(AkshareDataset):
    """
    China stock financing (THS), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_stock_financing_ths"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_stock_financing_ths"

    """

    name: ClassVar[str] = "macro_cn_stock_financing_ths"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "股票筹资（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="募集资金",
            description="报告月募集资金",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="首发募集资金",
            description="报告月首发募集资金",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="增发募集资金",
            description="报告月增发募集资金",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="配股募集资金",
            description="报告月配股募集资金",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "募集资金", "首发募集资金", "增发募集资金", "配股募集资金"]
    method: ClassVar[str] = "macro_china_stock_financing_ths"
