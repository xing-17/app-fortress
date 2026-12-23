from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnCentralBankBalance(AkshareDataset):
    """
    PBOC monetary authority balance sheet, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_central_bank_balance"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_central_bank_balance"

    """

    name: ClassVar[str] = "macro_cn_central_bank_balance"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "央行货币当局资产负债（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计时间",
            description="指标所属统计期",
        ),
        ColumnAnnotation(
            name="国外资产",
            description="货币当局资产负债表期末国外资产",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="外汇",
            description="货币当局资产负债表期末外汇",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="货币黄金",
            description="货币当局资产负债表期末货币黄金",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其他国外资产",
            description="货币当局资产负债表期末其他国外资产",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="对政府债权",
            description="货币当局资产负债表期末对政府债权",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其中:中央政府",
            description="货币当局资产负债表期末其中的:中央政府",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="对其他存款性公司债权",
            description="货币当局资产负债表期末对其他存款性公司债权",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="对其他金融性公司债权",
            description="货币当局资产负债表期末对其他金融性公司债权",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="对非货币金融机构债权",
            description="货币当局资产负债表期末对非货币金融机构债权",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="对非金融性公司债权",
            description="货币当局资产负债表期末对非金融性公司债权",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其他资产",
            description="货币当局资产负债表期末其他资产",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="总资产",
            description="货币当局资产负债表期末总资产",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="储备货币",
            description="货币当局资产负债表期末储备货币",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="发行货币",
            description="货币当局资产负债表期末发行货币",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="金融性公司存款",
            description="货币当局资产负债表期末金融性公司存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其他存款性公司",
            description="货币当局资产负债表期末其他存款性公司",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其他金融性公司",
            description="货币当局资产负债表期末其他金融性公司",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="对金融机构负债",
            description="货币当局资产负债表期末对金融机构负债",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="准备金存款",
            description="货币当局资产负债表期末准备金存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="非金融性公司存款",
            description="货币当局资产负债表期末非金融性公司存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="活期存款",
            description="货币当局资产负债表期末活期存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="债券",
            description="货币当局资产负债表期末债券",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="国外负债",
            description="货币当局资产负债表期末国外负债",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="政府存款",
            description="货币当局资产负债表期末政府存款",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="自有资金",
            description="货币当局资产负债表期末自有资金",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="其他负债",
            description="货币当局资产负债表期末其他负债",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="总负债",
            description="货币当局资产负债表期末总负债",
            unit="亿元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "统计时间",
        "国外资产",
        "外汇",
        "货币黄金",
        "其他国外资产",
        "对政府债权",
        "其中:中央政府",
        "对其他存款性公司债权",
        "对其他金融性公司债权",
        "对非货币金融机构债权",
        "对非金融性公司债权",
        "其他资产",
        "总资产",
        "储备货币",
        "发行货币",
        "金融性公司存款",
        "其他存款性公司",
        "其他金融性公司",
        "对金融机构负债",
        "准备金存款",
        "非金融性公司存款",
        "活期存款",
        "债券",
        "国外负债",
        "政府存款",
        "自有资金",
        "其他负债",
        "总负债",
    ]
    method: ClassVar[str] = "macro_china_central_bank_balance"
