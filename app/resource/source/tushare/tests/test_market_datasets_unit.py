from __future__ import annotations

import pandas as pd
import polars as pl
import pytest

from app.resource.source.tushare import TushareSource


@pytest.fixture
def source(log_stream):
    return TushareSource(name="ts", key="k", log_stream=log_stream)


# dataset -> (tushare method, a raw frame, the `date` it must be partitioned by)
WINDOW_CASES = {
    "delta_rate_shibor": (
        "shibor",
        pd.DataFrame({"date": ["20261217", "20261218"], "on": [1.3, 1.31], "1w": [1.33, 1.34], "1y": [1.4, 1.41]}),
        ["2026-12-17", "2026-12-18"],
    ),
    "delta_rate_lpr": (
        "shibor_lpr",
        pd.DataFrame({"date": ["20261120"], "1y": [3.0], "5y": [3.5]}),
        ["2026-11-20"],
    ),
    "delta_rate_cbyield": (
        "yc_cb",
        pd.DataFrame(
            {
                "trade_date": ["20261218", "20261218"],
                "ts_code": ["1001.CB"] * 2,
                "curve_name": ["中债国债收益率曲线"] * 2,
                "curve_type": ["0", "1"],
                "curve_term": [0.0, 1],
                "yield": [1.2, 1.3],
            }
        ),
        ["2026-12-18"] * 2,
    ),
    "delta_fx_dayline": (
        "fx_daily",
        pd.DataFrame(
            {
                "ts_code": ["USDCNH.FXCM"],
                "trade_date": ["20261218"],
                "bid_open": [6.9],
                "bid_close": [6.9],
                "bid_high": [6.9],
                "bid_low": [6.9],
                "ask_open": [6.9],
                "ask_close": [6.9],
                "ask_high": [6.9],
                "ask_low": [6.9],
                "tick_qty": [3],
            }
        ),
        ["2026-12-18"],
    ),
    "delta_fx_midrate": (
        "fx_midrate",
        pd.DataFrame({"trade_date": ["20261218"], "ts_code": ["CNYUSD"], "mid_rate": [670]}),
        ["2026-12-18"],
    ),
    "delta_market_dailyinfo": (
        "daily_info",
        pd.DataFrame(
            {
                "trade_date": ["20261218"],
                "ts_code": ["SZ_MARKET"],
                "ts_name": ["深圳市场"],
                "com_count": [2908],
                "total_share": [27836.9],
                "float_share": [24765.11],
                "total_mv": [360002.2],
                "float_mv": [307092.42],
                "amount": [7270.59],
                "vol": [None],
                "trans_count": [None],
                "pe": [24.59],
                "tr": [2.11],
                "exchange": ["SZ"],
            }
        ),
        ["2026-12-18"],
    ),
    "delta_future_dayline": (
        "fut_daily",
        pd.DataFrame(
            {
                "ts_code": ["IF2701.CFX"],
                "trade_date": ["20261218"],
                "pre_close": [4700],
                "pre_settle": [4700],
                "open": [4710],
                "high": [4720],
                "low": [4690],
                "close": [4710],
                "settle": [4712],
                "change1": [10],
                "change2": [12],
                "vol": [100],
                "amount": [1000],
                "oi": [500],
                "oi_chg": [5],
            }
        ),
        ["2026-12-18"],
    ),
    "delta_option_dayline": (
        "opt_daily",
        pd.DataFrame(
            {
                "ts_code": ["10012909.SH"],
                "trade_date": ["20261218"],
                "exchange": ["SSE"],
                "pre_settle": [0.1],
                "pre_close": [0.1],
                "open": [0.1],
                "high": [0.1],
                "low": [0.1],
                "close": [0.1],
                "settle": [0.1],
                "vol": [10],
                "amount": [1],
                "oi": [5],
            }
        ),
        ["2026-12-18"],
    ),
    "delta_option_factor": (
        "opt_factor",
        pd.DataFrame(
            {
                "trade_date": ["20261218"],
                "ts_code": ["10012909.SH"],
                "contract_name": ["500ETF沽1月6250"],
                "contract_id": ["10012909"],
                "symbol": ["510500P2601M06250"],
                "call_put": ["认沽"],
                "delta": [-0.5],
                "gamma": [1],
                "theta": [-0.1],
                "vega": [0.2],
                "rho": [-0.01],
            }
        ),
        ["2026-12-18"],
    ),
}


@pytest.mark.parametrize("name", list(WINDOW_CASES))
class TestWindowDatasets:
    def test_date_is_the_fact_date_not_the_run_day(self, source, api, name):
        _method, _frame, _expected = WINDOW_CASES[name]
        api.frames[_method] = _frame
        _dataset = source.dataset(name)
        _df = _dataset.transform(_dataset.fetch({"start_date": "20261218", "end_date": "20261218"}))
        assert _df["date"].to_list() == _expected
        assert _df.schema["date"] == pl.String
        assert _dataset.partitions == ["date"]

    def test_the_window_goes_to_tushare_as_given_with_every_column(self, source, api, name):
        _dataset = source.dataset(name)
        _dataset.fetch({"start_date": "2026-12-18", "end_date": "2026-12-18"})
        assert len(api.calls) == 1
        assert (api.calls[0]["start_date"], api.calls[0]["end_date"]) == ("20261218", "20261218")
        assert api.calls[0]["fields"] == ",".join(_dataset.origin)

    def test_empty_tushare_result_stays_empty(self, source, api, name):
        _dataset = source.dataset(name)
        assert _dataset.transform(_dataset.fetch()).is_empty()

    def test_every_column_is_annotated(self, source, api, name):
        _method, _frame, _ = WINDOW_CASES[name]
        api.frames[_method] = _frame
        _dataset = source.dataset(name)
        _df = _dataset.transform(_dataset.fetch({"start_date": "20261218", "end_date": "20261218"}))
        assert set(_df.columns) <= {_a.name for _a in _dataset.column_annotations}


class TestRateRenames:
    def test_shibor_terms_get_names_safe_for_sql(self, source, api):
        api.frames["shibor"] = WINDOW_CASES["delta_rate_shibor"][1]
        _dataset = source.dataset("delta_rate_shibor")
        _df = _dataset.transform(_dataset.fetch({"start_date": "20261218", "end_date": "20261218"}))
        assert {"rate_on", "rate_1w", "rate_1y"} <= set(_df.columns)
        assert not {"on", "1w", "1y"} & set(_df.columns)
        assert _df.schema["rate_on"] == pl.Float64

    def test_lpr_terms_get_names_not_starting_with_a_digit(self, source, api):
        api.frames["shibor_lpr"] = WINDOW_CASES["delta_rate_lpr"][1]
        _dataset = source.dataset("delta_rate_lpr")
        _df = _dataset.transform(_dataset.fetch({"start_date": "20261120", "end_date": "20261120"}))
        assert _df.columns[:3] == ["date", "lpr_1y", "lpr_5y"]


class TestFundDividend:
    @staticmethod
    def _rows(*days: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "ts_code": ["159569.SZ"] * len(days),
                "ann_date": list(days),
                "imp_anndate": list(days),
                "base_date": ["20261210"] * len(days),
                "div_proc": ["实施"] * len(days),
                "record_date": ["20261222"] * len(days),
                "ex_date": ["20261223"] * len(days),
                "pay_date": ["20261225"] * len(days),
                "earpay_date": [None] * len(days),
                "net_ex_date": ["20261223"] * len(days),
                "div_cash": [0.0339] * len(days),
                "base_unit": [None] * len(days),
                "ear_distr": [8.7e7] * len(days),
                "ear_amount": [None] * len(days),
                "account_date": [None] * len(days),
                "base_year": [None] * len(days),
            }
        )

    def test_every_day_of_the_window_is_one_call_by_ann_date(self, source, api):
        api.frames["fund_div"] = self._rows("20261217", "20261219")
        _dataset = source.dataset("delta_fund_dividend")
        _df = _dataset.fetch({"start_date": "2026-12-17", "end_date": "2026-12-19"})
        assert [_c["ann_date"] for _c in api.calls] == ["20261217", "20261218", "20261219"]
        assert all("start_date" not in _c and "end_date" not in _c for _c in api.calls)
        assert _df["ann_date"].to_list() == ["20261217", "20261219"]

    def test_one_day_window_is_one_call(self, source, api):
        _dataset = source.dataset("delta_fund_dividend")
        _dataset.fetch({"start_date": "20261218", "end_date": "20261218"})
        assert [_c["ann_date"] for _c in api.calls] == ["20261218"]
        assert api.calls[0]["fields"] == ",".join(_dataset.origin)

    @pytest.mark.parametrize("given", [{"ann_date": "20261218"}, {"ex_date": "20261223"}, {"ts_code": "159569.SZ"}])
    def test_a_given_filter_is_a_single_call_without_a_window(self, source, api, given):
        _dataset = source.dataset("delta_fund_dividend")
        _dataset.fetch(given)
        assert len(api.calls) == 1
        assert not {"start_date", "end_date"} & set(api.calls[0])

    def test_date_is_the_announcement_date_and_empty_dates_parse(self, source, api):
        api.frames["fund_div"] = self._rows("20261218")
        _dataset = source.dataset("delta_fund_dividend")
        _df = _dataset.transform(_dataset.fetch({"ann_date": "20261218"}))
        assert _df["date"].to_list() == ["2026-12-18"]
        assert _df.schema["ex_date"] == pl.Date
        assert _df.schema["earpay_date"] == pl.Date
        assert _df["earpay_date"].null_count() == 1
        assert _df.schema["base_unit"] == pl.Float64

    def test_annotations_cover_the_origin_and_date(self, source):
        _dataset = source.dataset("delta_fund_dividend")
        assert [_a.name for _a in _dataset.column_annotations] == [*_dataset.origin, "date"]

    def test_days_without_rows_leave_an_empty_result(self, source, api):
        _dataset = source.dataset("delta_fund_dividend")
        assert _dataset.transform(_dataset.fetch()).is_empty()
