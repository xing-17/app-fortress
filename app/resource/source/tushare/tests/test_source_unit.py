from __future__ import annotations

from datetime import timedelta

import pandas as pd
import polars as pl
import pytest

from app.internal.logstream import LogStream
from app.internal.util.clock import IClock
from app.resource.source.tushare import TushareSource
from app.resource.source.tushare.dataset import TushareDeltaDataset
from app.resource.source.tushare.datasets.full_tradedates import FullTradedates
from app.setting._source import TushareSourceSetting


@pytest.fixture
def source(log_stream):
    return TushareSource(name="ts", key="k", log_stream=log_stream)


class TestTushareSource:
    def test_empty_key_is_rejected(self):
        with pytest.raises(ValueError, match="key"):
            TushareSource(name="ts", key="")

    def test_non_positive_ttl_is_rejected(self):
        with pytest.raises(ValueError, match="ttl_hours"):
            TushareSource(name="ts", key="k", ttl_hours=0)

    def test_unknown_dataset_raises(self, source):
        with pytest.raises(ValueError, match="not found"):
            source.dataset("nope")

    def test_dataset_is_bound_to_source_resources(self, source):
        _dataset = source.dataset("full_tradedates")
        assert isinstance(_dataset, FullTradedates)
        assert _dataset.log_stream is source.log_stream

    def test_datasets_share_the_source_session(self, source):
        assert source.dataset("full_tradedates").session is source._session

    def test_key_is_not_in_repr_or_export(self, source):
        assert "'k'" not in repr(source)
        assert "key" not in source.export()

    def test_from_setting_builds_source(self):
        _stream = LogStream(name="given", console_verbose=False)
        _source = TushareSource.from_setting(
            TushareSourceSetting(name="ts", key="k", session_ttl_hours=2), log_stream=_stream
        )
        assert _source.name == "ts"
        assert _source.key == "k"
        assert _source.ttl_hours == 2
        assert _source.log_stream is _stream

    def test_names_say_the_load_type(self, source):
        for _name in source.list_dataset_names():
            _delta = issubclass(source.get_dataset_class(_name), TushareDeltaDataset)
            assert _name.startswith("delta_" if _delta else "full_"), _name


class TestTradedatesTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.tradecal = pd.DataFrame(
            {
                "exchange": ["SSE", "SSE"],
                "cal_date": ["20240101", "20240102"],
                "is_open": [0, 1],
                "pretrade_date": ["20231229", "20231229"],
            }
        )
        _dataset = source.dataset("full_tradedates")
        _df = _dataset.transform(_dataset.fetch())
        assert _df.height == 2
        assert _df.schema["cal_date"] == pl.Date
        assert _df.schema["pretrade_date"] == pl.Date
        assert _df.schema["is_open"] == pl.Boolean
        assert _df["is_open"].to_list() == [False, True]
        assert "snapshotdate" in _df.columns

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("full_tradedates")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFIndexTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.etfindex = pd.DataFrame(
            {
                "ts_code": ["000068.SH", "000001.SH"],
                "indx_name": ["上证自然资源指数", "上证综合指数"],
                "pub_date": ["20100528", "19910715"],
                "base_date": ["20031231", "19901219"],
                "bp": [1000, 100],
            }
        )
        _dataset = source.dataset("full_etf_index")
        _df = _dataset.transform(_dataset.fetch())
        assert _df.height == 2
        assert _df.schema["pub_date"] == pl.Date
        assert _df.schema["base_date"] == pl.Date
        assert _df.schema["bp"] == pl.Float64
        assert "snapshotdate" in _df.columns

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("full_etf_index")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFDaylineTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.funddaily = pd.DataFrame(
            {
                "ts_code": ["510330.SH"],
                "trade_date": ["20250618"],
                "open": [4.008],
                "high": [4.024],
                "low": [3.996],
                "close": [4.017],
                "pre_close": [4.014],
                "change": [0.003],
                "pct_chg": [0.0747],
                "vol": [382896],
                "amount": [153574.446],
            }
        )
        _dataset = source.dataset("delta_etf_dayline")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20250618"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["vol"] == pl.Float64
        assert api.calls[-1]["trade_date"] == "20250618"

    def test_no_params_fetches_today_and_the_day_before(self, source, api):
        _dataset = source.dataset("delta_etf_dayline")
        _dataset.fetch()
        _today = IClock.current("Asia/Shanghai")
        assert api.calls[-1]["end_date"] == _today.strftime("%Y%m%d")
        assert api.calls[-1]["start_date"] == (_today - timedelta(days=1)).strftime("%Y%m%d")

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("delta_etf_dayline")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFAdjfactorTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.fundadj = pd.DataFrame(
            {
                "ts_code": ["513100.SH"],
                "trade_date": ["20190926"],
                "adj_factor": [1],
            }
        )
        _dataset = source.dataset("delta_etf_adjfactor")
        _df = _dataset.transform(_dataset.fetch({"ts_code": "513100.SH"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["adj_factor"] == pl.Float64
        assert api.calls[-1]["ts_code"] == "513100.SH"
        assert "start_date" in api.calls[-1]

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("delta_etf_adjfactor")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFLimitTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.etflimit = pd.DataFrame(
            {
                "trade_date": ["20260625"],
                "ts_code": ["159001.SZ"],
                "pre_close": [100],
                "up_limit": [110.001],
                "down_limit": [90.001],
                "asset_type": ["ETF"],
                "exchange": ["SZSE"],
            }
        )
        _dataset = source.dataset("delta_etf_limit")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20260625"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["pre_close"] == pl.Float64
        assert _df.schema["up_limit"] == pl.Float64
        assert api.calls[-1]["trade_date"] == "20260625"

    def test_all_columns_are_requested_by_default(self, source, api):
        _dataset = source.dataset("delta_etf_limit")
        _dataset.fetch()
        assert api.calls[-1]["fields"] == ",".join(_dataset.origin)

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("delta_etf_limit")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFTechfactorTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.fundfactorpro = pd.DataFrame(
            {
                "ts_code": ["510330.SH"],
                "trade_date": ["20250618"],
                "trade_date_doris": [None],
                "close": [4.017],
                "vol": [382896],
                "macd_bfq": [1],
                "ma_bfq_5": [4.0],
            }
        )
        _dataset = source.dataset("delta_etf_techfactor")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20250618"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["trade_date_doris"] == pl.String
        assert _df.schema["vol"] == pl.Float64
        assert _df.schema["macd_bfq"] == pl.Float64
        assert api.calls[-1]["trade_date"] == "20250618"

    def test_origin_matches_the_annotations(self, source):
        _dataset = source.dataset("delta_etf_techfactor")
        assert [_a.name for _a in _dataset.column_annotations] == _dataset.origin

    def test_coolant_paces_the_pages(self, source):
        assert source.dataset("delta_etf_techfactor").coolant.interval == 2

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("delta_etf_techfactor")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFSharesizeTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.etfsharesize = pd.DataFrame(
            {
                "trade_date": ["20250618"],
                "ts_code": ["510330.SH"],
                "etf_name": ["沪深300ETF华夏"],
                "total_share": [100],
                "total_size": [400.5],
                "nav": [4.01],
                "close": [4.017],
                "exchange": ["SSE"],
            }
        )
        _dataset = source.dataset("delta_etf_sharesize")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20250618"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["total_share"] == pl.Float64
        assert _df.schema["nav"] == pl.Float64
        assert api.calls[-1]["trade_date"] == "20250618"
        assert api.calls[-1]["fields"] == ",".join(_dataset.origin)

    def test_default_window_reaches_yesterday(self, source, api):
        _dataset = source.dataset("delta_etf_sharesize")
        _dataset.fetch()
        _call = api.calls[-1]
        assert _call["start_date"] == (IClock.current("Asia/Shanghai") - timedelta(days=1)).strftime("%Y%m%d")
        assert "trade_date" not in _call

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("delta_etf_sharesize")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFBasketTransform:
    def test_shbasket_turns_dash_into_null(self, source, api):
        api.etfshcons = pd.DataFrame(
            {
                "trade_date": ["20260615", "20260615"],
                "ts_code": ["517030.SH", "517030.SH"],
                "con_code": ["000001.SZ", "00001.HK"],
                "con_name": ["平安银行", "长和"],
                "qty": [1100, 0],
                "sub_flag": ["允许", "必须"],
                "cpr": ["15", "-"],
                "rdr": ["60", "-"],
                "sca": ["12364.000", "0.000"],
                "exchange": ["SZ", "HK"],
            }
        )
        _dataset = source.dataset("delta_etf_shbasket")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20260615"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["qty"] == pl.Int64
        assert _df["cpr"].to_list() == [15.0, None]
        assert _df["rdr"].to_list() == [60.0, None]
        assert _df["sca"].to_list() == [12364.0, 0.0]
        assert api.calls[-1]["fields"] == ",".join(_dataset.origin)

    def test_szbasket_types_the_columns(self, source, api):
        api.etfszcons = pd.DataFrame(
            {
                "trade_date": ["20260625"],
                "ts_code": ["159051.SZ"],
                "con_code": ["159900.SZ"],
                "con_name": ["申赎现金"],
                "qty": [0],
                "sub_flag": ["必须"],
                "cpr": [0.0],
                "rdr": [0.0],
                "sub_cc": [512407.5],
                "red_cc": [141173.9],
                "exchange": ["SZ"],
            }
        )
        _dataset = source.dataset("delta_etf_szbasket")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20260625"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["sub_cc"] == pl.Float64
        assert _df["red_cc"].to_list() == [141173.9]

    @pytest.mark.parametrize("name", ["delta_etf_shbasket", "delta_etf_szbasket"])
    def test_origin_matches_the_annotations_and_the_pages_fit_a_window(self, source, name):
        _dataset = source.dataset(name)
        assert [_a.name for _a in _dataset.column_annotations] == _dataset.origin
        assert _dataset.paginate.end_page >= 300

    @pytest.mark.parametrize("name", ["delta_etf_shbasket", "delta_etf_szbasket"])
    def test_empty_tushare_result_stays_empty(self, source, api, name):
        _dataset = source.dataset(name)
        assert _dataset.transform(_dataset.fetch()).is_empty()
