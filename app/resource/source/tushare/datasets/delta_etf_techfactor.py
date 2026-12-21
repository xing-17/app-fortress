from __future__ import annotations

from typing import ClassVar

import polars as pl

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.accessory.coolant.coolant import Coolant
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDeltaDataset


class DeltaETFTechfactor(TushareDeltaDataset):
    """
    Tushare ETF technical factor (pro) dataset, partitioned by date

    The `_bfq` factors are computed on unadjusted prices, the parameters of each factor are in its column annotation.
    Tushare limits this API to 30 calls per minute with 5000 points (500 with 8000 or more),
    so the coolant sleeps 2 seconds between pages and between days. It does not pause between two `run` calls,
    a backfill that runs day by day has to pace itself.

    Args:
    ----------
        name (str):
            Dataset name, fixed to "delta_etf_techfactor"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["date"]
        method (str):
            Tushare API method name, fixed to "fund_factor_pro"
        paginate (Paginate):
            Pagination configuration, 8000 rows per page (the API maximum) and at most 100 pages
        coolant (Coolant):
            Fixed sleep between pages and between days, overridden to 2 seconds

    Methods:
    ----------
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Parse `trade_date` into dates, keep `trade_date_doris` as string cast every other factor to float and add `date`.

    """

    name: ClassVar[str] = "delta_etf_techfactor"
    partitions: ClassVar[list[str]] = ["date"]
    description: ClassVar[str] = "Dataset for Tushare ETF technical factors (pro), unadjusted."
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="ts_code", description="基金代码"),
        ColumnAnnotation(name="trade_date", description="交易日期"),
        ColumnAnnotation(name="trade_date_doris", description="日期"),
        ColumnAnnotation(name="open", description="开盘价"),
        ColumnAnnotation(name="high", description="最高价"),
        ColumnAnnotation(name="low", description="最低价"),
        ColumnAnnotation(name="close", description="收盘价"),
        ColumnAnnotation(name="pre_close", description="昨收价"),
        ColumnAnnotation(name="change", description="涨跌额"),
        ColumnAnnotation(name="pct_change", description="涨跌幅(未复权)"),
        ColumnAnnotation(name="vol", description="成交量(手)"),
        ColumnAnnotation(name="amount", description="成交额(千元)"),
        ColumnAnnotation(name="asi_bfq", description="振动升降指标-OPEN, CLOSE, HIGH, LOW, M1=26, M2=10"),
        ColumnAnnotation(name="asit_bfq", description="振动升降指标-OPEN, CLOSE, HIGH, LOW, M1=26, M2=10"),
        ColumnAnnotation(name="atr_bfq", description="真实波动N日平均值-CLOSE, HIGH, LOW, N=20"),
        ColumnAnnotation(name="bbi_bfq", description="BBI多空指标-CLOSE, M1=3, M2=6, M3=12, M4=20"),
        ColumnAnnotation(name="bias1_bfq", description="BIAS乖离率-CLOSE, L1=6, L2=12, L3=24"),
        ColumnAnnotation(name="bias2_bfq", description="BIAS乖离率-CLOSE, L1=6, L2=12, L3=24"),
        ColumnAnnotation(name="bias3_bfq", description="BIAS乖离率-CLOSE, L1=6, L2=12, L3=24"),
        ColumnAnnotation(name="boll_lower_bfq", description="BOLL指标，布林带-CLOSE, N=20, P=2"),
        ColumnAnnotation(name="boll_mid_bfq", description="BOLL指标，布林带-CLOSE, N=20, P=2"),
        ColumnAnnotation(name="boll_upper_bfq", description="BOLL指标，布林带-CLOSE, N=20, P=2"),
        ColumnAnnotation(name="brar_ar_bfq", description="BRAR情绪指标-OPEN, CLOSE, HIGH, LOW, M1=26"),
        ColumnAnnotation(name="brar_br_bfq", description="BRAR情绪指标-OPEN, CLOSE, HIGH, LOW, M1=26"),
        ColumnAnnotation(name="cci_bfq", description="顺势指标又叫CCI指标-CLOSE, HIGH, LOW, N=14"),
        ColumnAnnotation(name="cr_bfq", description="CR价格动量指标-CLOSE, HIGH, LOW, N=20"),
        ColumnAnnotation(name="dfma_dif_bfq", description="平行线差指标-CLOSE, N1=10, N2=50, M=10"),
        ColumnAnnotation(name="dfma_difma_bfq", description="平行线差指标-CLOSE, N1=10, N2=50, M=10"),
        ColumnAnnotation(name="dmi_adx_bfq", description="动向指标-CLOSE, HIGH, LOW, M1=14, M2=6"),
        ColumnAnnotation(name="dmi_adxr_bfq", description="动向指标-CLOSE, HIGH, LOW, M1=14, M2=6"),
        ColumnAnnotation(name="dmi_mdi_bfq", description="动向指标-CLOSE, HIGH, LOW, M1=14, M2=6"),
        ColumnAnnotation(name="dmi_pdi_bfq", description="动向指标-CLOSE, HIGH, LOW, M1=14, M2=6"),
        ColumnAnnotation(name="downdays", description="连跌天数"),
        ColumnAnnotation(name="updays", description="连涨天数"),
        ColumnAnnotation(name="dpo_bfq", description="区间震荡线-CLOSE, M1=20, M2=10, M3=6"),
        ColumnAnnotation(name="madpo_bfq", description="区间震荡线-CLOSE, M1=20, M2=10, M3=6"),
        ColumnAnnotation(name="ema_bfq_10", description="指数移动平均-N=10"),
        ColumnAnnotation(name="ema_bfq_20", description="指数移动平均-N=20"),
        ColumnAnnotation(name="ema_bfq_250", description="指数移动平均-N=250"),
        ColumnAnnotation(name="ema_bfq_30", description="指数移动平均-N=30"),
        ColumnAnnotation(name="ema_bfq_5", description="指数移动平均-N=5"),
        ColumnAnnotation(name="ema_bfq_60", description="指数移动平均-N=60"),
        ColumnAnnotation(name="ema_bfq_90", description="指数移动平均-N=90"),
        ColumnAnnotation(name="emv_bfq", description="简易波动指标-HIGH, LOW, VOL, N=14, M=9"),
        ColumnAnnotation(name="maemv_bfq", description="简易波动指标-HIGH, LOW, VOL, N=14, M=9"),
        ColumnAnnotation(name="expma_12_bfq", description="EMA指数平均数指标-CLOSE, N1=12, N2=50"),
        ColumnAnnotation(name="expma_50_bfq", description="EMA指数平均数指标-CLOSE, N1=12, N2=50"),
        ColumnAnnotation(name="kdj_bfq", description="KDJ指标-CLOSE, HIGH, LOW, N=9, M1=3, M2=3"),
        ColumnAnnotation(name="kdj_d_bfq", description="KDJ指标-CLOSE, HIGH, LOW, N=9, M1=3, M2=3"),
        ColumnAnnotation(name="kdj_k_bfq", description="KDJ指标-CLOSE, HIGH, LOW, N=9, M1=3, M2=3"),
        ColumnAnnotation(
            name="ktn_down_bfq", description="肯特纳交易通道, N选20日，ATR选10日-CLOSE, HIGH, LOW, N=20, M=10"
        ),
        ColumnAnnotation(
            name="ktn_mid_bfq", description="肯特纳交易通道, N选20日，ATR选10日-CLOSE, HIGH, LOW, N=20, M=10"
        ),
        ColumnAnnotation(
            name="ktn_upper_bfq", description="肯特纳交易通道, N选20日，ATR选10日-CLOSE, HIGH, LOW, N=20, M=10"
        ),
        ColumnAnnotation(name="lowdays", description="LOWRANGE(LOW)表示当前最低价是近多少周期内最低价的最小值"),
        ColumnAnnotation(name="topdays", description="TOPRANGE(HIGH)表示当前最高价是近多少周期内最高价的最大值"),
        ColumnAnnotation(name="ma_bfq_10", description="简单移动平均-N=10"),
        ColumnAnnotation(name="ma_bfq_20", description="简单移动平均-N=20"),
        ColumnAnnotation(name="ma_bfq_250", description="简单移动平均-N=250"),
        ColumnAnnotation(name="ma_bfq_30", description="简单移动平均-N=30"),
        ColumnAnnotation(name="ma_bfq_5", description="简单移动平均-N=5"),
        ColumnAnnotation(name="ma_bfq_60", description="简单移动平均-N=60"),
        ColumnAnnotation(name="ma_bfq_90", description="简单移动平均-N=90"),
        ColumnAnnotation(name="macd_bfq", description="MACD指标-CLOSE, SHORT=12, LONG=26, M=9"),
        ColumnAnnotation(name="macd_dea_bfq", description="MACD指标-CLOSE, SHORT=12, LONG=26, M=9"),
        ColumnAnnotation(name="macd_dif_bfq", description="MACD指标-CLOSE, SHORT=12, LONG=26, M=9"),
        ColumnAnnotation(name="mass_bfq", description="梅斯线-HIGH, LOW, N1=9, N2=25, M=6"),
        ColumnAnnotation(name="ma_mass_bfq", description="梅斯线-HIGH, LOW, N1=9, N2=25, M=6"),
        ColumnAnnotation(name="mfi_bfq", description="MFI指标是成交量的RSI指标-CLOSE, HIGH, LOW, VOL, N=14"),
        ColumnAnnotation(name="mtm_bfq", description="动量指标-CLOSE, N=12, M=6"),
        ColumnAnnotation(name="mtmma_bfq", description="动量指标-CLOSE, N=12, M=6"),
        ColumnAnnotation(name="obv_bfq", description="能量潮指标-CLOSE, VOL"),
        ColumnAnnotation(name="psy_bfq", description="投资者对股市涨跌产生心理波动的情绪指标-CLOSE, N=12, M=6"),
        ColumnAnnotation(name="psyma_bfq", description="投资者对股市涨跌产生心理波动的情绪指标-CLOSE, N=12, M=6"),
        ColumnAnnotation(name="roc_bfq", description="变动率指标-CLOSE, N=12, M=6"),
        ColumnAnnotation(name="maroc_bfq", description="变动率指标-CLOSE, N=12, M=6"),
        ColumnAnnotation(name="rsi_bfq_12", description="RSI指标-CLOSE, N=12"),
        ColumnAnnotation(name="rsi_bfq_24", description="RSI指标-CLOSE, N=24"),
        ColumnAnnotation(name="rsi_bfq_6", description="RSI指标-CLOSE, N=6"),
        ColumnAnnotation(name="taq_down_bfq", description="唐安奇通道(海龟)交易指标-HIGH, LOW, 20"),
        ColumnAnnotation(name="taq_mid_bfq", description="唐安奇通道(海龟)交易指标-HIGH, LOW, 20"),
        ColumnAnnotation(name="taq_up_bfq", description="唐安奇通道(海龟)交易指标-HIGH, LOW, 20"),
        ColumnAnnotation(name="trix_bfq", description="三重指数平滑平均线-CLOSE, M1=12, M2=20"),
        ColumnAnnotation(name="trma_bfq", description="三重指数平滑平均线-CLOSE, M1=12, M2=20"),
        ColumnAnnotation(name="vr_bfq", description="VR容量比率-CLOSE, VOL, M1=26"),
        ColumnAnnotation(name="wr_bfq", description="W&R 威廉指标-CLOSE, HIGH, LOW, N=10, N1=6"),
        ColumnAnnotation(name="wr1_bfq", description="W&R 威廉指标-CLOSE, HIGH, LOW, N=10, N1=6"),
        ColumnAnnotation(name="xsii_td1_bfq", description="薛斯通道II-CLOSE, HIGH, LOW, N=102, M=7"),
        ColumnAnnotation(name="xsii_td2_bfq", description="薛斯通道II-CLOSE, HIGH, LOW, N=102, M=7"),
        ColumnAnnotation(name="xsii_td3_bfq", description="薛斯通道II-CLOSE, HIGH, LOW, N=102, M=7"),
        ColumnAnnotation(name="xsii_td4_bfq", description="薛斯通道II-CLOSE, HIGH, LOW, N=102, M=7"),
        ColumnAnnotation(name="date", description="数据日期，即交易日期(trade_date)"),
    ]
    origin: ClassVar[list[str]] = [
        "ts_code",
        "trade_date",
        "trade_date_doris",
        "open",
        "high",
        "low",
        "close",
        "pre_close",
        "change",
        "pct_change",
        "vol",
        "amount",
        "asi_bfq",
        "asit_bfq",
        "atr_bfq",
        "bbi_bfq",
        "bias1_bfq",
        "bias2_bfq",
        "bias3_bfq",
        "boll_lower_bfq",
        "boll_mid_bfq",
        "boll_upper_bfq",
        "brar_ar_bfq",
        "brar_br_bfq",
        "cci_bfq",
        "cr_bfq",
        "dfma_dif_bfq",
        "dfma_difma_bfq",
        "dmi_adx_bfq",
        "dmi_adxr_bfq",
        "dmi_mdi_bfq",
        "dmi_pdi_bfq",
        "downdays",
        "updays",
        "dpo_bfq",
        "madpo_bfq",
        "ema_bfq_10",
        "ema_bfq_20",
        "ema_bfq_250",
        "ema_bfq_30",
        "ema_bfq_5",
        "ema_bfq_60",
        "ema_bfq_90",
        "emv_bfq",
        "maemv_bfq",
        "expma_12_bfq",
        "expma_50_bfq",
        "kdj_bfq",
        "kdj_d_bfq",
        "kdj_k_bfq",
        "ktn_down_bfq",
        "ktn_mid_bfq",
        "ktn_upper_bfq",
        "lowdays",
        "topdays",
        "ma_bfq_10",
        "ma_bfq_20",
        "ma_bfq_250",
        "ma_bfq_30",
        "ma_bfq_5",
        "ma_bfq_60",
        "ma_bfq_90",
        "macd_bfq",
        "macd_dea_bfq",
        "macd_dif_bfq",
        "mass_bfq",
        "ma_mass_bfq",
        "mfi_bfq",
        "mtm_bfq",
        "mtmma_bfq",
        "obv_bfq",
        "psy_bfq",
        "psyma_bfq",
        "roc_bfq",
        "maroc_bfq",
        "rsi_bfq_12",
        "rsi_bfq_24",
        "rsi_bfq_6",
        "taq_down_bfq",
        "taq_mid_bfq",
        "taq_up_bfq",
        "trix_bfq",
        "trma_bfq",
        "vr_bfq",
        "wr_bfq",
        "wr1_bfq",
        "xsii_td1_bfq",
        "xsii_td2_bfq",
        "xsii_td3_bfq",
        "xsii_td4_bfq",
    ]
    method: ClassVar[str] = "fund_factor_pro"
    paginate: ClassVar[Paginate] = Paginate(
        page_size=8000,
        end_page=100,
    )
    # [Inherited] jitter: ClassVar[Jitter]
    coolant: ClassVar[Coolant] = Coolant(  # 30 calls per minute
        interval=2,
    )
    # [Inherited] retry: ClassVar[Retry]

    # Columns that are not float: the code, the dates
    _NON_FLOAT: ClassVar[tuple[str, ...]] = ("ts_code", "trade_date", "trade_date_doris")

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        df: pl.DataFrame = self._col_format_date_value(
            df,
            cols=["trade_date"],
        )
        # The doc types it as None, a column of nulls would be written as the Null type
        if "trade_date_doris" in df.columns:
            df = df.with_columns(pl.col("trade_date_doris").cast(pl.String))
        df: pl.DataFrame = self._col_ensure_float_columns(
            df,
            cols=[_c for _c in self.origin if _c not in self._NON_FLOAT],
        )
        df: pl.DataFrame = self._col_add_date(df)
        return df
