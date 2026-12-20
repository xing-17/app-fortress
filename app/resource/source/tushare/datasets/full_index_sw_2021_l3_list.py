from __future__ import annotations

from typing import ClassVar

from app.resource.source.tushare.datasets.full_index_sw_2021_l1_list import FullIndexSW2021L1List


class FullIndexSW2021L3List(FullIndexSW2021L1List):
    """
    Tushare SW (申万) 2021 level 3 industry list dataset, partitioned by snapshotdate

    Same as `full_index_sw_2021_l1_list`, with `level=L3` fixed.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_index_sw_2021_l3_list"
        fixed_params (dict[str, str]):
            Params always sent to Tushare, fixed to `level=L3` and `src=SW2021`

    """

    name: ClassVar[str] = "full_index_sw_2021_l3_list"
    description: ClassVar[str] = "Dataset for Tushare SW 2021 level 3 industry list."
    fixed_params: ClassVar[dict[str, str]] = {"level": "L3", "src": "SW2021"}
