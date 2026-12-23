from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnDeposit(AkshareDataset):
    """
    China RMB and foreign currency deposits, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_deposit"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_deposit"

    """

    name: ClassVar[str] = "macro_cn_deposit"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "本外币存款（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="当月",
            description="本外币存款当月金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="同比增长",
            description="本外币存款当月同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="环比增长",
            description="本外币存款当月环比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="累计",
            description="本外币存款期末余额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "当月", "同比增长", "环比增长", "累计"]
    method: ClassVar[str] = "macro_china_deposit"
