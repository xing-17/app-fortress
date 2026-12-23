from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnStockMarketCap(AkshareDataset):
    """
    Shanghai and Shenzhen stock market monthly trading statistics, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_stock_market_cap"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_stock_market_cap"

    """

    name: ClassVar[str] = "macro_cn_stock_market_cap"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "沪深股票市场月度交易统计（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="数据日期",
            description="交易统计所属月份",
        ),
        ColumnAnnotation(
            name="发行总股本-上海",
            description="上海市场当月发行总股本",
            unit="亿股",
        ),
        ColumnAnnotation(
            name="发行总股本-深圳",
            description="深圳市场当月发行总股本",
            unit="亿股",
        ),
        ColumnAnnotation(
            name="市价总值-上海",
            description="上海市场当月市价总值",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="市价总值-深圳",
            description="深圳市场当月市价总值",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="成交金额-上海",
            description="上海市场当月成交金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="成交金额-深圳",
            description="深圳市场当月成交金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="成交量-上海",
            description="上海市场当月成交量",
            unit="亿股",
        ),
        ColumnAnnotation(
            name="成交量-深圳",
            description="深圳市场当月成交量",
            unit="亿股",
        ),
        ColumnAnnotation(
            name="A股最高综合股价指数-上海",
            description="上海市场当月A股最高综合股价指数",
            unit="点",
        ),
        ColumnAnnotation(
            name="A股最高综合股价指数-深圳",
            description="深圳市场当月A股最高综合股价指数",
            unit="点",
        ),
        ColumnAnnotation(
            name="A股最低综合股价指数-上海",
            description="上海市场当月A股最低综合股价指数",
            unit="点",
        ),
        ColumnAnnotation(
            name="A股最低综合股价指数-深圳",
            description="深圳市场当月A股最低综合股价指数",
            unit="点",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "数据日期",
        "发行总股本-上海",
        "发行总股本-深圳",
        "市价总值-上海",
        "市价总值-深圳",
        "成交金额-上海",
        "成交金额-深圳",
        "成交量-上海",
        "成交量-深圳",
        "A股最高综合股价指数-上海",
        "A股最高综合股价指数-深圳",
        "A股最低综合股价指数-上海",
        "A股最低综合股价指数-深圳",
    ]
    method: ClassVar[str] = "macro_china_stock_market_cap"
