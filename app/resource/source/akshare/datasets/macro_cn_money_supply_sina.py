from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnMoneySupplySina(AkshareDataset):
    """
    China money supply (Sina), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_money_supply_sina"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_money_supply_sina"

    """

    name: ClassVar[str] = "macro_cn_money_supply_sina"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "货币供应量（新浪财经）（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计时间",
            description="指标所属统计期",
        ),
        ColumnAnnotation(
            name="货币和准货币（广义货币M2）",
            description="月末货币和准货币（广义货币M2）",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="货币和准货币（广义货币M2）同比增长",
            description="月末货币和准货币（广义货币M2）同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="货币(狭义货币M1)",
            description="月末货币(狭义货币M1)",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="货币(狭义货币M1)同比增长",
            description="月末货币(狭义货币M1)同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="流通中现金(M0)",
            description="月末流通中现金(M0)",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="流通中现金(M0)同比增长",
            description="月末流通中现金(M0)同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="活期存款",
            description="月末活期存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="活期存款同比增长",
            description="月末活期存款同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="准货币",
            description="月末准货币",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="准货币同比增长",
            description="月末准货币同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="定期存款",
            description="月末定期存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="定期存款同比增长",
            description="月末定期存款同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="储蓄存款",
            description="月末储蓄存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="储蓄存款同比增长",
            description="月末储蓄存款同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="其他存款",
            description="月末其他存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其他存款同比增长",
            description="月末其他存款同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "统计时间",
        "货币和准货币（广义货币M2）",
        "货币和准货币（广义货币M2）同比增长",
        "货币(狭义货币M1)",
        "货币(狭义货币M1)同比增长",
        "流通中现金(M0)",
        "流通中现金(M0)同比增长",
        "活期存款",
        "活期存款同比增长",
        "准货币",
        "准货币同比增长",
        "定期存款",
        "定期存款同比增长",
        "储蓄存款",
        "储蓄存款同比增长",
        "其他存款",
        "其他存款同比增长",
    ]
    method: ClassVar[str] = "macro_china_money_supply_sina"
