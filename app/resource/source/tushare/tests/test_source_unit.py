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


class TestIndexListTransform:
    def test_fetch_covers_every_market_and_transform_types_the_columns(self, source, api):
        api.indexbasic = {
            "SSE": pd.DataFrame(
                {
                    "ts_code": ["000001.SH"],
                    "name": ["上证指数"],
                    "market": ["SSE"],
                    "base_date": ["19901219"],
                    "base_point": [100],
                    "list_date": ["19910715"],
                    "exp_date": [None],
                }
            ),
            "SW": pd.DataFrame(
                {
                    "ts_code": ["801010.SI"],
                    "name": ["农林牧渔"],
                    "market": ["SW"],
                    "base_date": ["19991230"],
                    "base_point": [1000.0],
                    "list_date": ["20000101"],
                    "exp_date": [None],
                }
            ),
        }
        _dataset = source.dataset("full_index_list")
        _df = _dataset.transform(_dataset.fetch())
        assert sorted(_df["market"].to_list()) == ["SSE", "SW"]
        assert [_c["market"] for _c in api.calls] == _dataset.markets
        assert _df.schema["base_date"] == pl.Date
        assert _df.schema["list_date"] == pl.Date
        assert _df.schema["base_point"] == pl.Float64
        assert "snapshotdate" in _df.columns

    def test_given_market_is_fetched_alone(self, source, api):
        _dataset = source.dataset("full_index_list")
        _dataset.fetch({"market": "SW"})
        assert [_c["market"] for _c in api.calls] == ["SW"]
        assert api.calls[-1]["fields"] == ",".join(_dataset.origin)

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("full_index_list")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestIndexTechfactorFetch:
    @staticmethod
    def _bars(*days: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "ts_code": ["000001.SH"] * len(days),
                "trade_date": list(days),
                "close": [3300] * len(days),
                "vol": [1000] * len(days),
                "macd_bfq": [1] * len(days),
            }
        )

    def test_every_date_of_the_window_is_one_call_without_ts_code(self, source, api):
        api.idxfactorpro = self._bars("20261218", "20261220")
        _dataset = source.dataset("delta_index_techfactor")
        _df = _dataset.fetch({"start_date": "2026-12-18", "end_date": "2026-12-20"})
        assert [_c["trade_date"] for _c in api.calls] == ["20261218", "20261219", "20261220"]
        assert all("ts_code" not in _c and "start_date" not in _c for _c in api.calls)
        assert _df["trade_date"].to_list() == ["20261218", "20261220"]

    def test_default_window_ends_today_and_asks_for_all_columns(self, source, api):
        _dataset = source.dataset("delta_index_techfactor")
        _dataset.fetch()
        assert len(api.calls) == _dataset.lookback_days + 1
        assert api.calls[-1]["fields"] == ",".join(_dataset.origin)

    def test_given_trade_date_is_a_single_call(self, source, api):
        _dataset = source.dataset("delta_index_techfactor")
        _dataset.fetch({"trade_date": "2026-12-19"})
        assert [_c["trade_date"] for _c in api.calls] == ["20261219"]

    def test_given_ts_code_is_passed_through(self, source, api):
        _dataset = source.dataset("delta_index_techfactor")
        _dataset.fetch({"ts_code": "000001.SH", "trade_date": "20261219"})
        assert len(api.calls) == 1
        assert api.calls[0]["ts_code"] == "000001.SH"

    def test_transform_types_the_columns(self, source, api):
        api.idxfactorpro = self._bars("20261218")
        _dataset = source.dataset("delta_index_techfactor")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20261218"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["close"] == pl.Float64
        assert _df.schema["vol"] == pl.Float64
        assert _df.schema["macd_bfq"] == pl.Float64
        assert _dataset.partitions == ["date"]

    def test_origin_matches_the_annotations(self, source):
        _dataset = source.dataset("delta_index_techfactor")
        assert [_a.name for _a in _dataset.column_annotations] == [*_dataset.origin, "date"]

    def test_coolant_paces_the_calls(self, source):
        assert source.dataset("delta_index_techfactor").coolant.interval == 2

    def test_dates_without_rows_leave_an_empty_result(self, source, api):
        _dataset = source.dataset("delta_index_techfactor")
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
        assert _dataset.partitions == ["date"]
        assert _df["date"].n_unique() == 1
        assert api.calls[-1]["trade_date"] == "20250618"

    def test_no_params_fetches_today_only(self, source, api):
        _dataset = source.dataset("delta_etf_dayline")
        _dataset.fetch()
        _today = IClock.current("Asia/Shanghai")
        assert [_c["trade_date"] for _c in api.calls] == [_today.strftime("%Y%m%d")]
        assert all("start_date" not in _c and "end_date" not in _c for _c in api.calls)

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
        assert "trade_date" in api.calls[-1]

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
        assert [_a.name for _a in _dataset.column_annotations] == [*_dataset.origin, "date"]

    def test_coolant_paces_the_pages(self, source):
        assert source.dataset("delta_etf_techfactor").coolant.interval == 2

    def test_window_is_fetched_date_by_date(self, source, api):
        _dataset = source.dataset("delta_etf_techfactor")
        _dataset.fetch({"start_date": "20250617", "end_date": "20250618"})
        assert [_c["trade_date"] for _c in api.calls] == ["20250617", "20250618"]
        assert all("start_date" not in _c and "end_date" not in _c for _c in api.calls)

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
        _today = IClock.current("Asia/Shanghai")
        assert [_c["trade_date"] for _c in api.calls] == [
            (_today - timedelta(days=1)).strftime("%Y%m%d"),
            _today.strftime("%Y%m%d"),
        ]

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("delta_etf_sharesize")
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestETFBasketTransform:
    @pytest.fixture(autouse=True)
    def _open_days(self, api):
        api.tradecal = pd.DataFrame({"cal_date": ["20260615", "20260625"]})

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
        api.etfbasic = pd.DataFrame({"ts_code": ["517030.SH"]})
        _dataset = source.dataset("delta_etf_shbasket")
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20260615"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["qty"] == pl.Int64
        assert _df["cpr"].to_list() == [15.0, None]
        assert _df["rdr"].to_list() == [60.0, None]
        assert _df["sca"].to_list() == [12364.0, 0.0]
        assert api.calls[-1]["fields"] == ",".join(_dataset.origin)

    def test_shbasket_loops_over_the_sse_etf_codes(self, source, api):
        api.etfbasic = pd.DataFrame({"ts_code": ["510050.SH", "517030.SH"]})
        _dataset = source.dataset("delta_etf_shbasket")
        _dataset.fetch({"trade_date": "20260615"})
        assert api.calls[0]["exchange"] == "SSE"
        assert api.calls[1]["exchange"] == "SH"
        assert sorted(_c["ts_code"] for _c in api.calls[2:]) == ["510050.SH", "517030.SH"]

    @pytest.mark.parametrize("name", ["delta_etf_shbasket", "delta_etf_szbasket"])
    def test_a_closed_day_is_only_the_calendar_call(self, source, api, name):
        api.tradecal = pd.DataFrame()
        api.etfbasic = pd.DataFrame({"ts_code": ["510050.SH"]})
        _dataset = source.dataset(name)
        assert _dataset.fetch({"trade_date": "20260613"}).is_empty()
        assert [_c.get("exchange") for _c in api.calls] == ["SSE"]

    def test_a_window_is_narrowed_to_its_trading_days(self, source, api):
        api.etfbasic = pd.DataFrame({"ts_code": ["510050.SH"]})
        _dataset = source.dataset("delta_etf_shbasket")
        _dataset.fetch({"start_date": "20260613", "end_date": "20260626"})
        assert (api.calls[-1]["start_date"], api.calls[-1]["end_date"]) == ("20260615", "20260625")

    def test_shbasket_with_a_code_is_a_single_call(self, source, api):
        _dataset = source.dataset("delta_etf_shbasket")
        _dataset.fetch({"ts_code": "517030.SH", "trade_date": "20260615"})
        assert len(api.calls) == 1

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
        api.etfbasic = pd.DataFrame({"ts_code": ["159051.SZ"]})
        _df = _dataset.transform(_dataset.fetch({"trade_date": "20260625"}))
        assert _df.schema["trade_date"] == pl.Date
        assert _df.schema["sub_cc"] == pl.Float64
        assert _df["red_cc"].to_list() == [141173.9]

    @pytest.mark.parametrize("name", ["delta_etf_shbasket", "delta_etf_szbasket"])
    def test_origin_matches_the_annotations_and_the_pages_fit_a_window(self, source, name):
        _dataset = source.dataset(name)
        assert [_a.name for _a in _dataset.column_annotations] == [*_dataset.origin, "date"]
        assert _dataset.paginate.end_page >= 300

    @pytest.mark.parametrize("name", ["delta_etf_shbasket", "delta_etf_szbasket"])
    def test_empty_tushare_result_stays_empty(self, source, api, name):
        _dataset = source.dataset(name)
        assert _dataset.transform(_dataset.fetch()).is_empty()


class TestStockList:
    def test_statuses_and_dates(self, source, monkeypatch):
        dataset = source.dataset("full_stock_list")
        calls = []

        def fetch_page(self, method, params):
            calls.append((method, params))
            if params["list_status"] != "D":
                return pl.DataFrame()
            return pl.DataFrame({"list_date": ["20000101"], "delist_date": ["20240101"]})

        monkeypatch.setattr(type(dataset), "call", fetch_page)
        frame = dataset.transform(dataset.fetch())
        assert [p["list_status"] for _, p in calls] == ["L", "D", "P", "G"]
        assert all(m == "stock_basic" and p["fields"] == ",".join(dataset.origin) for m, p in calls)
        assert frame.height == 1
        assert frame.schema["list_date"] == frame.schema["delist_date"] == pl.Date
        assert "snapshotdate" in frame.columns
        calls.clear()
        assert dataset.fetch({"list_status": "L"}).is_empty()
        assert len(calls) == 1 and calls[0][1]["list_status"] == "L"


class TestStockST:
    def test_daily_list(self, source, api, monkeypatch):
        dataset = source.dataset("delta_stock_st")
        rows = pd.DataFrame([["000001.SZ", "ST测试", "20260625", "ST", "风险警示"]], columns=dataset.origin)

        def stock_st(**params):
            api.calls.append(params)
            return rows

        monkeypatch.setattr(api, "stock_st", stock_st, raising=False)
        frame = dataset.transform(dataset.fetch({"trade_date": "20260625"}))
        assert api.calls[-1]["fields"] == "ts_code,name,trade_date,type,type_name"
        assert api.calls[-1]["limit"] == 1000
        assert frame.schema["trade_date"] == pl.Date
        assert frame["date"].to_list() == ["2026-06-25"]
