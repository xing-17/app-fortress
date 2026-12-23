from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnVegetableBasket(AkshareDataset):
    """
    China vegetable basket wholesale price index, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_vegetable_basket"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_vegetable_basket"

    """

    name: ClassVar[str] = "macro_cn_vegetable_basket"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "菜篮子产品批发价格指数（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="最新值",
            description="菜篮子产品批发价格指数在该观测日的数值",
        ),
        ColumnAnnotation(
            name="涨跌幅",
            description="菜篮子产品批发价格指数相对上期的涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近3月涨跌幅",
            description="菜篮子产品批发价格指数近3月涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近6月涨跌幅",
            description="菜篮子产品批发价格指数近6月涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近1年涨跌幅",
            description="菜篮子产品批发价格指数近1年涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近2年涨跌幅",
            description="菜篮子产品批发价格指数近2年涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近3年涨跌幅",
            description="菜篮子产品批发价格指数近3年涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "日期",
        "最新值",
        "涨跌幅",
        "近3月涨跌幅",
        "近6月涨跌幅",
        "近1年涨跌幅",
        "近2年涨跌幅",
        "近3年涨跌幅",
    ]
    method: ClassVar[str] = "macro_china_vegetable_basket"
