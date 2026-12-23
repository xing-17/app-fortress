from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.constant.sourceprovider import SourceProvider
from app.internal.util.clock import IClock
from app.protocol.constant.constant import WriteMode
from app.resource.source._common._dataset import BaseDataset

# NBS 70-city residential price survey. AKShare takes two city names per call.
CITIES = """
北京 天津 石家庄 太原 呼和浩特 沈阳 大连 长春 哈尔滨 上海 南京 杭州 宁波 合肥 福州 厦门 南昌 济南 青岛 郑州
武汉 长沙 广州 深圳 南宁 海口 重庆 成都 贵阳 昆明 西安 兰州 西宁 银川 乌鲁木齐
唐山 秦皇岛 包头 丹东 锦州 吉林 牡丹江 无锡 徐州 扬州 温州 金华 蚌埠 安庆 泉州 九江 赣州 烟台 济宁
洛阳 平顶山 宜昌 襄阳 岳阳 常德 韶关 湛江 惠州 桂林 北海 三亚 泸州 南充 遵义 大理
""".split()

NBS = {
    "macro_china_nbs_nation": dict(kind="年度数据", path="人口 > 总人口", period="1949-"),
    "macro_china_nbs_region": dict(
        kind="分省季度数据", path="国民经济核算 > 地区生产总值", indicator="地区生产总值_累计值(亿元)", period="1949-"
    ),
}


class AkshareDataset(BaseDataset):
    """
    Base class for AKShare China macro datasets, declared in `datasets/macro_cn_<name>.py`.

    Every run pulls the whole upstream history through the AKShare function named by `method`
    and stores it as one `snapshotdate` partition (dated in Asia/Shanghai).
    A subclass whose upstream is queried by date range overrides `partitions`, `fetch` and `transform`.

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.AKSHARE
        name (str):
            Dataset name, declared by the subclass
        partitions (list[str]):
            Partition keys of the dataset, default is ["snapshotdate"]
        frequency (FrequencyOption):
            Update frequency, fixed to FrequencyOption.DAY
        write_mode (WriteMode):
            Fixed to WriteMode.OVERWRITE, a run of the same day replaces the snapshot
        method (str):
            AKShare function called by `fetch()`, declared by the subclass

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Call the AKShare function and return the full upstream history, `params` are ignored.
            An empty result raises ValueError so that nothing is committed.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Add the `snapshotdate` column.

    """

    provider = SourceProvider.AKSHARE
    partitions = ["snapshotdate"]
    frequency = FrequencyOption.DAY
    write_mode = WriteMode.OVERWRITE
    method: ClassVar[str]

    def fetch(self, params: dict | None = None) -> pl.DataFrame:
        import akshare as ak
        import pandas as pd

        call = getattr(ak, self.method)
        if self.method == "macro_china_new_house_price":
            frames = []
            for first, second in zip(CITIES[::2], CITIES[1::2], strict=True):
                part = call(city_first=first, city_second=second)
                if set(part["城市"]) != {first, second}:
                    raise ValueError(f"Incomplete city pair: {first}, {second}")
                frames.append(part)
            raw = pd.concat(frames, ignore_index=True)
        else:
            raw = call(**NBS.get(self.method, {}))
        if raw.empty:
            raise ValueError(f"{self.method} returned an empty snapshot")
        if self.method in NBS:
            # Preserve index labels and keep new periods out of the physical schema.
            key = "region" if "indicator" in NBS[self.method] else "indicator"
            raw = raw.rename_axis(key).reset_index().melt(id_vars=key, var_name="period", value_name="value")
            if key == "region":
                raw["indicator"] = NBS[self.method]["indicator"]
        elif not isinstance(raw.index, pd.RangeIndex):
            raw = raw.reset_index()
        # Mixed object columns may contain numbers alongside upstream placeholders.
        for col in raw.columns:
            if raw[col].dtype != object:
                continue
            if pd.api.types.infer_dtype(raw[col], skipna=True).startswith("mixed"):
                raw[col] = raw[col].astype("string")
        return pl.from_pandas(raw)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return df.with_columns(pl.lit(IClock.current_snapshotdate("Asia/Shanghai")).alias("snapshotdate"))
