from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnMoneySupplyEm(AkshareDataset):
    """
    China money supply (Eastmoney), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_money_supply_em"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_money_supply_em"

    """

    name: ClassVar[str] = "macro_cn_money_supply_em"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "货币供应量（东方财富）（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="货币和准货币(M2)-数量(亿元)",
            description="月末货币和准货币(M2)数量(亿元)",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="货币和准货币(M2)-同比增长",
            description="月末货币和准货币(M2)同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="货币和准货币(M2)-环比增长",
            description="月末货币和准货币(M2)环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="货币(M1)-数量(亿元)",
            description="月末货币(M1)数量(亿元)",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="货币(M1)-同比增长",
            description="月末货币(M1)同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="货币(M1)-环比增长",
            description="月末货币(M1)环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="流通中的现金(M0)-数量(亿元)",
            description="月末流通中的现金(M0)数量(亿元)",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="流通中的现金(M0)-同比增长",
            description="月末流通中的现金(M0)同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="流通中的现金(M0)-环比增长",
            description="月末流通中的现金(M0)环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "货币和准货币(M2)-数量(亿元)",
        "货币和准货币(M2)-同比增长",
        "货币和准货币(M2)-环比增长",
        "货币(M1)-数量(亿元)",
        "货币(M1)-同比增长",
        "货币(M1)-环比增长",
        "流通中的现金(M0)-数量(亿元)",
        "流通中的现金(M0)-同比增长",
        "流通中的现金(M0)-环比增长",
    ]
    method: ClassVar[str] = "macro_china_money_supply_em"
