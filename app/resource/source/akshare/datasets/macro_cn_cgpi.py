from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnCgpi(AkshareDataset):
    """
    China corporate goods price index (CGPI), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_cgpi"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_cgpi"

    """

    name: ClassVar[str] = "macro_cn_cgpi"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "企业商品价格指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="总指数-指数值",
            description="总指数当期值",
        ),
        ColumnAnnotation(
            name="总指数-同比增长",
            description="总指数同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="总指数-环比增长",
            description="总指数环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="农产品-指数值",
            description="农产品当期值",
        ),
        ColumnAnnotation(
            name="农产品-同比增长",
            description="农产品同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="农产品-环比增长",
            description="农产品环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="矿产品-指数值",
            description="矿产品当期值",
        ),
        ColumnAnnotation(
            name="矿产品-同比增长",
            description="矿产品同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="矿产品-环比增长",
            description="矿产品环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="煤油电-指数值",
            description="煤油电当期值",
        ),
        ColumnAnnotation(
            name="煤油电-同比增长",
            description="煤油电同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="煤油电-环比增长",
            description="煤油电环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "总指数-指数值",
        "总指数-同比增长",
        "总指数-环比增长",
        "农产品-指数值",
        "农产品-同比增长",
        "农产品-环比增长",
        "矿产品-指数值",
        "矿产品-同比增长",
        "矿产品-环比增长",
        "煤油电-指数值",
        "煤油电-同比增长",
        "煤油电-环比增长",
    ]
    method: ClassVar[str] = "macro_china_cgpi"
