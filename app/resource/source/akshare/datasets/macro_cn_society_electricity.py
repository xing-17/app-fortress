from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnSocietyElectricity(AkshareDataset):
    """
    China electricity consumption by category, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_society_electricity"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_society_electricity"

    """

    name: ClassVar[str] = "macro_cn_society_electricity"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "全社会用电分类情况表（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计时间",
            description="指标所属统计期",
        ),
        ColumnAnnotation(
            name="全社会用电量",
            description="报告期全社会用电量",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="全社会用电量同比",
            description="报告期全社会用电量同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="各行业用电量合计",
            description="报告期各行业用电量合计",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="各行业用电量合计同比",
            description="报告期各行业用电量合计同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="第一产业用电量",
            description="报告期第一产业用电量",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="第一产业用电量同比",
            description="报告期第一产业用电量同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="第二产业用电量",
            description="报告期第二产业用电量",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="第二产业用电量同比",
            description="报告期第二产业用电量同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="第三产业用电量",
            description="报告期第三产业用电量",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="第三产业用电量同比",
            description="报告期第三产业用电量同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="城乡居民生活用电量合计",
            description="报告期城乡居民生活用电量合计",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="城乡居民生活用电量合计同比",
            description="报告期城乡居民生活用电量合计同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="城镇居民用电量",
            description="报告期城镇居民用电量",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="城镇居民用电量同比",
            description="报告期城镇居民用电量同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="乡村居民用电量",
            description="报告期乡村居民用电量",
            unit="万千瓦时",
        ),
        ColumnAnnotation(
            name="乡村居民用电量同比",
            description="报告期乡村居民用电量同比",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "统计时间",
        "全社会用电量",
        "全社会用电量同比",
        "各行业用电量合计",
        "各行业用电量合计同比",
        "第一产业用电量",
        "第一产业用电量同比",
        "第二产业用电量",
        "第二产业用电量同比",
        "第三产业用电量",
        "第三产业用电量同比",
        "城乡居民生活用电量合计",
        "城乡居民生活用电量合计同比",
        "城镇居民用电量",
        "城镇居民用电量同比",
        "乡村居民用电量",
        "乡村居民用电量同比",
    ]
    method: ClassVar[str] = "macro_china_society_electricity"
