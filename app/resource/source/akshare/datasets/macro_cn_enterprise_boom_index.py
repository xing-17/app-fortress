from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnEnterpriseBoomIndex(AkshareDataset):
    """
    China enterprise boom and entrepreneur confidence index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_enterprise_boom_index"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_enterprise_boom_index"

    """

    name: ClassVar[str] = "macro_cn_enterprise_boom_index"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "企业景气及企业家信心指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="季度",
            description="统计季度或年初至报告期末的累计季度范围",
        ),
        ColumnAnnotation(
            name="企业景气指数-指数",
            description="企业景气指数当期值",
        ),
        ColumnAnnotation(
            name="企业景气指数-同比",
            description="企业景气指数同比变化率",
            unit="%",
        ),
        ColumnAnnotation(
            name="企业景气指数-环比",
            description="企业景气指数环比变化率",
            unit="%",
        ),
        ColumnAnnotation(
            name="企业家信心指数-指数",
            description="企业家信心指数当期值",
        ),
        ColumnAnnotation(
            name="企业家信心指数-同比",
            description="企业家信心指数同比变化率",
            unit="%",
        ),
        ColumnAnnotation(
            name="企业家信心指数-环比",
            description="企业家信心指数环比变化率",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "季度",
        "企业景气指数-指数",
        "企业景气指数-同比",
        "企业景气指数-环比",
        "企业家信心指数-指数",
        "企业家信心指数-同比",
        "企业家信心指数-环比",
    ]
    method: ClassVar[str] = "macro_china_enterprise_boom_index"
