from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaRateLpr(TushareDeltaDataset):
    """
    Tushare LPR (loan prime rate) dataset, partitioned by date

    LPR is published at 09:00 (China time) of the 20th of a month (the next working day when it is a holiday),
    so most runs return nothing. The terms `1y` and `5y` start with a digit and are renamed to `lpr_1y`, `lpr_5y`.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_rate_lpr"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "shibor_lpr"
        paginate (Paginate):
            Pagination configuration, 4000 rows per page (the API maximum) and at most 100 pages

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `date` into dates, cast the rates to float and rename them, `date` becomes the partition value.

    """

    name: ClassVar[str] = "delta_rate_lpr"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare LPR loan prime rates, 1 year and 5 year."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="date",
            description="数据日期，即LPR发布日期",
        ),
        ColumnAnnotation(
            name="lpr_1y",
            description="1年期贷款市场报价利率(%)",
        ),
        ColumnAnnotation(
            name="lpr_5y",
            description="5年期以上贷款市场报价利率(%)",
        ),
    ]
    origin: ClassVar[list[str]] = [
        "date",  # 日期(格式：YYYYMMDD)
        "1y",  # 1年贷款利率
        "5y",  # 5年贷款利率
    ]
    method: ClassVar[str] = "shibor_lpr"
    date_param: ClassVar[str] = "date"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=4000,
        end_page=100,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    # [Inherited] coolant: ClassVar[Coolant]
    # [Inherited] retry: ClassVar[Retry]

    _RENAME: ClassVar[dict[str, str]] = {
        "1y": "lpr_1y",
        "5y": "lpr_5y",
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
