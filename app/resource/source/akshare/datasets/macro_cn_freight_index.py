from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnFreightIndex(AkshareDataset):
    """
    China shipping freight index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_freight_index"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_freight_index"

    """

    name: ClassVar[str] = "macro_cn_freight_index"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "航贸运价指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="截止日期",
            description="运价指数观测截止日期",
        ),
        ColumnAnnotation(
            name="波罗的海好望角型船运价指数BCI",
            description="波罗的海好望角型船运价指数BCI当期观测值",
        ),
        ColumnAnnotation(
            name="灵便型船综合运价指数BHMI",
            description="灵便型船综合运价指数BHMI当期观测值",
        ),
        ColumnAnnotation(
            name="波罗的海超级大灵便型船BSI指数",
            description="波罗的海超级大灵便型船BSI指数当期观测值",
        ),
        ColumnAnnotation(
            name="波罗的海综合运价指数BDI",
            description="波罗的海综合运价指数BDI当期观测值",
        ),
        ColumnAnnotation(
            name="HRCI国际集装箱租船指数",
            description="HRCI国际集装箱租船指数当期观测值",
        ),
        ColumnAnnotation(
            name="油轮运价指数成品油运价指数BCTI",
            description="油轮运价指数成品油运价指数BCTI当期观测值",
        ),
        ColumnAnnotation(
            name="油轮运价指数原油运价指数BDTI",
            description="油轮运价指数原油运价指数BDTI当期观测值",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "截止日期",
        "波罗的海好望角型船运价指数BCI",
        "灵便型船综合运价指数BHMI",
        "波罗的海超级大灵便型船BSI指数",
        "波罗的海综合运价指数BDI",
        "HRCI国际集装箱租船指数",
        "油轮运价指数成品油运价指数BCTI",
        "油轮运价指数原油运价指数BDTI",
    ]
    method: ClassVar[str] = "macro_china_freight_index"
