from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnFixedAssetInvestment(AkshareDataset):
    """
    China urban fixed asset investment, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_fixed_asset_investment"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_fixed_asset_investment"

    """

    name: ClassVar[str] = "macro_cn_fixed_asset_investment"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "中国城镇固定资产投资（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="当月",
            description="中国城镇固定资产投资当月金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="同比增长",
            description="中国城镇固定资产投资当月同比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="环比增长",
            description="中国城镇固定资产投资当月环比增速",
            unit="%",
        ),
        ColumnAnnotation(
            name="自年初累计",
            description="中国城镇固定资产投资自年初累计金额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = ["月份", "当月", "同比增长", "环比增长", "自年初累计"]
    method: ClassVar[str] = "macro_china_fixed_asset_investment"
