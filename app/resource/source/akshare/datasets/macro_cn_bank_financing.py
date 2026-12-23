from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnBankFinancing(AkshareDataset):
    """
    China bank wealth management product issuance, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_bank_financing"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_bank_financing"

    """

    name: ClassVar[str] = "macro_cn_bank_financing"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "银行理财产品发行数量（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="日期",
            description="指标对应的观测日期",
        ),
        ColumnAnnotation(
            name="最新值",
            description="银行理财产品发行数量在该观测日的数值",
            unit="款",
        ),
        ColumnAnnotation(
            name="涨跌幅",
            description="银行理财产品发行数量相对上期的涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近3月涨跌幅",
            description="银行理财产品发行数量近3月涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近6月涨跌幅",
            description="银行理财产品发行数量近6月涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近1年涨跌幅",
            description="银行理财产品发行数量近1年涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近2年涨跌幅",
            description="银行理财产品发行数量近2年涨跌幅",
            unit="%",
        ),
        ColumnAnnotation(
            name="近3年涨跌幅",
            description="银行理财产品发行数量近3年涨跌幅",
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
    method: ClassVar[str] = "macro_china_bank_financing"
