from __future__ import annotations

from typing import ClassVar

from app.resource.source.tushare.datasets.full_index_sw_2021_l1_list import FullIndexSW2021L1List


class FullIndexSW2021L2List(FullIndexSW2021L1List):
    """
    Tushare SW (申万) 2021 level 2 industry list dataset, partitioned by snapshotdate

    Same as `full_index_sw_2021_l1_list`, with `level=L2` fixed.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "full_index_sw_2021_l2_list"
        fixed_params (dict[str, str]):
            Params always sent to Tushare, fixed to `level=L2` and `src=SW2021`

    """

    name: ClassVar[str] = "full_index_sw_2021_l2_list"
    description: ClassVar[str] = "Dataset for Tushare SW 2021 level 2 industry list."
    fixed_params: ClassVar[dict[str, str]] = {"level": "L2", "src": "SW2021"}
