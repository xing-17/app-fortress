from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.akshare.dataset import AkshareDataset


class MacroCnInsurance(AkshareDataset):
    """
    China insurance industry operations, a full-history snapshot of the upstream data saved per collection day.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "macro_cn_insurance"
        method (str):
            AKShare function called by `fetch()`, fixed to "macro_china_insurance"

    """

    name: ClassVar[str] = "macro_cn_insurance"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    description: ClassVar[str] = "保险业经营情况（AKShare 每日全量快照）"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="统计时间",
            description="指标所属统计期",
        ),
        ColumnAnnotation(
            name="省市地区",
            description="保险业务统计地区",
        ),
        ColumnAnnotation(
            name="原保险保费收入",
            description="该地区报告期原保险保费收入",
            unit="万元",
        ),
        ColumnAnnotation(
            name="财产险保费收入",
            description="该地区报告期财产险保费收入",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险保费收入",
            description="该地区报告期人身险保费收入",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险-寿险保费收入",
            description="该地区报告期人身险寿险保费收入",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险-健康险保费收入",
            description="该地区报告期人身险健康险保费收入",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险-意外险保费收入",
            description="该地区报告期人身险意外险保费收入",
            unit="万元",
        ),
        ColumnAnnotation(
            name="养老保险公司企业年金缴费",
            description="该地区报告期养老保险公司企业年金缴费",
            unit="万元",
        ),
        ColumnAnnotation(
            name="原保险赔付支出",
            description="该地区报告期原保险赔付支出",
            unit="万元",
        ),
        ColumnAnnotation(
            name="财产险保费赔付支出",
            description="该地区报告期财产险保费赔付支出",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险保费赔付支出",
            description="该地区报告期人身险保费赔付支出",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险-寿险赔付支出",
            description="该地区报告期人身险寿险赔付支出",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险-健康险赔付支出",
            description="该地区报告期人身险健康险赔付支出",
            unit="万元",
        ),
        ColumnAnnotation(
            name="人身险-意外险赔付支出",
            description="该地区报告期人身险意外险赔付支出",
            unit="万元",
        ),
        ColumnAnnotation(
            name="业务及管理费",
            description="该地区报告期业务及管理费",
            unit="万元",
        ),
        ColumnAnnotation(
            name="银行存款",
            description="该地区报告期银行存款",
            unit="万元",
        ),
        ColumnAnnotation(
            name="投资",
            description="该地区报告期投资",
            unit="万元",
        ),
        ColumnAnnotation(
            name="资产总额",
            description="该地区报告期资产总额",
            unit="万元",
        ),
        ColumnAnnotation(
            name="养老保险公司企业年金受托管理资产",
            description="该地区报告期养老保险公司企业年金受托管理资产",
            unit="万元",
        ),
        ColumnAnnotation(
            name="养老保险公司企业年金投资管理资产",
            description="该地区报告期养老保险公司企业年金投资管理资产",
            unit="万元",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="数据快照日期，按上海时区记录本次全量采集当天（YYYY-MM-DD）",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "统计时间",
        "省市地区",
        "原保险保费收入",
        "财产险保费收入",
        "人身险保费收入",
        "人身险-寿险保费收入",
        "人身险-健康险保费收入",
        "人身险-意外险保费收入",
        "养老保险公司企业年金缴费",
        "原保险赔付支出",
        "财产险保费赔付支出",
        "人身险保费赔付支出",
        "人身险-寿险赔付支出",
        "人身险-健康险赔付支出",
        "人身险-意外险赔付支出",
        "业务及管理费",
        "银行存款",
        "投资",
        "资产总额",
        "养老保险公司企业年金受托管理资产",
        "养老保险公司企业年金投资管理资产",
    ]
    method: ClassVar[str] = "macro_china_insurance"
