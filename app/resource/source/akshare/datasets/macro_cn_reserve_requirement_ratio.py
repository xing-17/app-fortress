from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnReserveRequirementRatio(AkshareDataset):
    """
    China reserve requirement ratio, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_reserve_requirement_ratio"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_reserve_requirement_ratio"

    """

    name: ClassVar[str] = "macro_cn_reserve_requirement_ratio"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "存款准备金率（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="公布时间",
            description="存款准备金率调整公告日期",
        ),
        ColumnAnnotation(
            name="生效时间",
            description="存款准备金率调整生效日期",
        ),
        ColumnAnnotation(
            name="大型金融机构-调整前",
            description="大型金融机构存款准备金率调整前水平",
            unit="%",
        ),
        ColumnAnnotation(
            name="大型金融机构-调整后",
            description="大型金融机构存款准备金率调整后水平",
            unit="%",
        ),
        ColumnAnnotation(
            name="大型金融机构-调整幅度",
            description="大型金融机构存款准备金率调整幅度",
            unit="个百分点",
        ),
        ColumnAnnotation(
            name="中小金融机构-调整前",
            description="中小金融机构存款准备金率调整前水平",
            unit="%",
        ),
        ColumnAnnotation(
            name="中小金融机构-调整后",
            description="中小金融机构存款准备金率调整后水平",
            unit="%",
        ),
        ColumnAnnotation(
            name="中小金融机构-调整幅度",
            description="中小金融机构存款准备金率调整幅度",
            unit="个百分点",
        ),
        ColumnAnnotation(
            name="消息公布次日指数涨跌-上证",
            description="存款准备金率消息公布次日指数涨跌上证",
            unit="%",
        ),
        ColumnAnnotation(
            name="消息公布次日指数涨跌-深证",
            description="存款准备金率消息公布次日指数涨跌深证",
            unit="%",
        ),
        ColumnAnnotation(
            name="备注",
            description="准备金率调整的补充说明",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "公布时间",
        "生效时间",
        "大型金融机构-调整前",
        "大型金融机构-调整后",
        "大型金融机构-调整幅度",
        "中小金融机构-调整前",
        "中小金融机构-调整后",
        "中小金融机构-调整幅度",
        "消息公布次日指数涨跌-上证",
        "消息公布次日指数涨跌-深证",
        "备注",
    ]
    method: ClassVar[str] = "macro_china_reserve_requirement_ratio"
