from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnCpi(AkshareDataset):
    """
    China consumer price index (CPI), a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_cpi"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_cpi"

    """

    name: ClassVar[str] = "macro_cn_cpi"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "居民消费价格指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="全国-当月",
            description="全国当月居民消费价格指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="全国-同比增长",
            description="全国居民消费价格同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="全国-环比增长",
            description="全国居民消费价格环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="全国-累计",
            description="全国累计居民消费价格指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="城市-当月",
            description="城市当月居民消费价格指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="城市-同比增长",
            description="城市居民消费价格同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="城市-环比增长",
            description="城市居民消费价格环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="城市-累计",
            description="城市累计居民消费价格指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="农村-当月",
            description="农村当月居民消费价格指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="农村-同比增长",
            description="农村居民消费价格同比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="农村-环比增长",
            description="农村居民消费价格环比增长",
            unit="%",
        ),
        ColumnAnnotation(
            name="农村-累计",
            description="农村累计居民消费价格指数（上年同期=100）",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "全国-当月",
        "全国-同比增长",
        "全国-环比增长",
        "全国-累计",
        "城市-当月",
        "城市-同比增长",
        "城市-环比增长",
        "城市-累计",
        "农村-当月",
        "农村-同比增长",
        "农村-环比增长",
        "农村-累计",
    ]
    method: ClassVar[str] = "macro_china_cpi"
