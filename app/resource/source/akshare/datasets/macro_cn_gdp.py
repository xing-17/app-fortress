from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnGdp(AkshareDataset):
    """
    China GDP and value added by industry, cumulative by quarter, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_gdp"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_gdp"

    """

    name: ClassVar[str] = "macro_cn_gdp"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "国内生产总值及三次产业增加值（季度累计）（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="季度",
            description="统计季度或年初至报告期末的累计季度范围",
        ),
        ColumnAnnotation(
            name="国内生产总值-绝对值",
            description="国内生产总值累计金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="国内生产总值-同比增长",
            description="国内生产总值累计同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="第一产业-绝对值",
            description="第一产业增加值累计金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="第一产业-同比增长",
            description="第一产业增加值累计同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="第二产业-绝对值",
            description="第二产业增加值累计金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="第二产业-同比增长",
            description="第二产业增加值累计同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="第三产业-绝对值",
            description="第三产业增加值累计金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="第三产业-同比增长",
            description="第三产业增加值累计同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "季度",
        "国内生产总值-绝对值",
        "国内生产总值-同比增长",
        "第一产业-绝对值",
        "第一产业-同比增长",
        "第二产业-绝对值",
        "第二产业-同比增长",
        "第三产业-绝对值",
        "第三产业-同比增长",
    ]
    method: ClassVar[str] = "macro_china_gdp"
