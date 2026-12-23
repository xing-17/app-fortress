from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnNewHousePrice(AkshareDataset):
    """
    70-city new and second-hand residential price indices, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_new_house_price"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_new_house_price"

    """

    name: ClassVar[str] = "macro_cn_new_house_price"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "70 城新建商品住宅和二手住宅价格指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="城市",
            description="房价调查城市",
        ),
        ColumnAnnotation(
            name="新建商品住宅价格指数-同比",
            description="新建商品住宅价格指数（上年同月=100）",
        ),
        ColumnAnnotation(
            name="新建商品住宅价格指数-环比",
            description="新建商品住宅价格指数（上月=100）",
        ),
        ColumnAnnotation(
            name="新建商品住宅价格指数-定基",
            description="新建商品住宅价格指数（基期=100）",
        ),
        ColumnAnnotation(
            name="二手住宅价格指数-同比",
            description="二手住宅价格指数（上年同月=100）",
        ),
        ColumnAnnotation(
            name="二手住宅价格指数-环比",
            description="二手住宅价格指数（上月=100）",
        ),
        ColumnAnnotation(
            name="二手住宅价格指数-定基",
            description="二手住宅价格指数（基期=100）",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "日期",
        "城市",
        "新建商品住宅价格指数-同比",
        "新建商品住宅价格指数-环比",
        "新建商品住宅价格指数-定基",
        "二手住宅价格指数-同比",
        "二手住宅价格指数-环比",
        "二手住宅价格指数-定基",
    ]
    method: ClassVar[str] = "macro_china_new_house_price"
