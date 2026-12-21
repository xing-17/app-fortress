from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaRateShibor(TushareDeltaDataset):
    """
    Tushare Shibor dataset, partitioned by date

    Shibor is published at about 11:00 (China time) of each trade date, one row per date.
    Tushare names the terms `on`, `1w` ..., which are SQL keywords or start with a digit,
    so they are renamed to `rate_on`, `rate_1w` ... in `transform`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_rate_shibor"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "shibor"
        paginate (Paginate):
            Pagination configuration, 2000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `date` into dates, cast the rates to float and rename them, `date` becomes the partition value.

    """

    name: ClassVar[str] = "delta_rate_shibor"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare Shibor rates, overnight to 1 year."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="date",
            description="数据日期，即Shibor发布日期",
        ),
        ColumnAnnotation(
            name="rate_on",
            description="隔夜(%)",
        ),
        ColumnAnnotation(
            name="rate_1w",
            description="1周(%)",
        ),
        ColumnAnnotation(
            name="rate_2w",
            description="2周(%)",
        ),
        ColumnAnnotation(
            name="rate_1m",
            description="1个月(%)",
        ),
        ColumnAnnotation(
            name="rate_3m",
            description="3个月(%)",
        ),
        ColumnAnnotation(
            name="rate_6m",
            description="6个月(%)",
        ),
        ColumnAnnotation(
            name="rate_9m",
            description="9个月(%)",
        ),
        ColumnAnnotation(
            name="rate_1y",
            description="1年(%)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "date",  # 日期(格式：YYYYMMDD)
        "on",  # 隔夜
        "1w",  # 1周
        "2w",  # 2周
        "1m",  # 1个月
        "3m",  # 3个月
        "6m",  # 6个月
        "9m",  # 9个月
        "1y",  # 1年
    ]
    method: ClassVar[str] = "shibor"
    date_param: ClassVar[str] = "date"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=2000,
        end_page=100,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    _RENAME: ClassVar[dict[str, str]] = {
        "on": "rate_on",
        "1w": "rate_1w",
        "2w": "rate_2w",
        "1m": "rate_1m",
        "3m": "rate_3m",
        "6m": "rate_6m",
        "9m": "rate_9m",
        "1y": "rate_1y",
    }

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["date"],
        )
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=list(self._RENAME),
        )
        df: pl.DataFrame = df.rename({_k: _v for _k, _v in self._RENAME.items() if _k in df.columns})
        df: pl.DataFrame = self._col_add_date(df, column="date")
        return df
