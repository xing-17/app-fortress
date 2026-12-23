from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnSocialFinancing(AkshareDataset):
    """
    China aggregate financing increment and composition, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_social_financing"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_social_financing"

    """

    name: ClassVar[str] = "macro_cn_social_financing"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "社会融资规模增量及构成（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="月份",
            description="统计月份",
        ),
        ColumnAnnotation(
            name="社会融资规模增量",
            description="当月社会融资规模增量",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-人民币贷款",
            description="当月人民币贷款增量",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-委托贷款外币贷款",
            description="外币贷款增量（折合人民币，保留上游原始列名）",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-委托贷款",
            description="当月委托贷款融资额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-信托贷款",
            description="当月信托贷款融资额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-未贴现银行承兑汇票",
            description="当月未贴现银行承兑汇票融资额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-企业债券",
            description="当月企业债券融资额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中-非金融企业境内股票融资",
            description="当月非金融企业境内股票融资额",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "月份",
        "社会融资规模增量",
        "其中-人民币贷款",
        "其中-委托贷款外币贷款",
        "其中-委托贷款",
        "其中-信托贷款",
        "其中-未贴现银行承兑汇票",
        "其中-企业债券",
        "其中-非金融企业境内股票融资",
    ]
    method: ClassVar[str] = "macro_china_social_financing"
