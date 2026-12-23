from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnCciCx(AkshareDataset):
    """
    Caixin commodity index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_cci_cx"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_cci_cx"

    """

    name: ClassVar[str] = "macro_cn_cci_cx"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "大宗商品指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="大宗商品指数",
            description="大宗商品指数本期观测值",
        ),
        ColumnAnnotation(
            name="变化值",
            description="大宗商品指数相对上一交易日的涨跌幅，首日为空",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["日期", "大宗商品指数", "变化值"]
    method: ClassVar[str] = "macro_china_cci_cx"
