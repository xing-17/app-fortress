from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnPassengerLoadFactor(AkshareDataset):
    """
    China civil aviation passenger load factor, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_passenger_load_factor"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_passenger_load_factor"

    """

    name: ClassVar[str] = "macro_cn_passenger_load_factor"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "民航客座率及载运率（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计时间",
            description="指标所属统计期",
        ),
        ColumnAnnotation(
            name="客座率",
            description="民航旅客客座率",
            unit="%",
        ),
        ColumnAnnotation(
            name="载运率",
            description="民航运输载运率",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["统计时间", "客座率", "载运率"]
    method: ClassVar[str] = "macro_china_passenger_load_factor"
