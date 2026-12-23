from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnRetailPriceIndex(AkshareDataset):
    """
    China retail price index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_retail_price_index"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_retail_price_index"

    """

    name: ClassVar[str] = "macro_cn_retail_price_index"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "商品零售价格指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计月份",
            description="价格指数所属月份",
        ),
        ColumnAnnotation(
            name="居民消费项目",
            description="零售价格调查的商品类别",
        ),
        ColumnAnnotation(
            name="零售商品价格指数",
            description="该商品类别的零售价格指数",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["统计月份", "居民消费项目", "零售商品价格指数"]
    method: ClassVar[str] = "macro_china_retail_price_index"
