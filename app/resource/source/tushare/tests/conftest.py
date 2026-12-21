from __future__ import annotations

import time

import pandas as pd
import pytest

from app.internal.logstream import LogStream
from app.resource.source.tushare.session import TushareSession


class FakeApi:
    """Stands in for `tushare.pro_api()`; `demo` honours limit/offset like a paginated endpoint."""

    def __init__(self) -> None:
        self.rows: list[tuple] = []
        self.calls: list[dict] = []
        self.fail_times: int = 0
        self.tradecal: pd.DataFrame = pd.DataFrame()
        self.etfindex: pd.DataFrame = pd.DataFrame()
        self.indexbasic: dict[str, pd.DataFrame] = {}
        self.idxfactorpro: pd.DataFrame = pd.DataFrame()
        self.funddaily: pd.DataFrame = pd.DataFrame()
        self.fundadj: pd.DataFrame = pd.DataFrame()
        self.etflimit: pd.DataFrame = pd.DataFrame()
        self.fundfactorpro: pd.DataFrame = pd.DataFrame()
        self.etfsharesize: pd.DataFrame = pd.DataFrame()
        self.etfshcons: pd.DataFrame = pd.DataFrame()
        self.etfszcons: pd.DataFrame = pd.DataFrame()
        self.etfbasic: pd.DataFrame = pd.DataFrame()
        self.frames: dict[str, pd.DataFrame] = {}

    # Serves frames[method], cut to the day when the call asks for one `ann_date`
    def _serve(self, method: str, params: dict) -> pd.DataFrame:
        self.calls.append(params)
        _frame: pd.DataFrame = self.frames.get(method, pd.DataFrame())
        if "ann_date" in params and "ann_date" in _frame.columns:
            return _frame[_frame["ann_date"] == params["ann_date"]]
        return _frame

    def shibor(self, **params) -> pd.DataFrame:
        return self._serve("shibor", params)

    def shibor_lpr(self, **params) -> pd.DataFrame:
        return self._serve("shibor_lpr", params)

    def fx_daily(self, **params) -> pd.DataFrame:
        return self._serve("fx_daily", params)

    def fx_midrate(self, **params) -> pd.DataFrame:
        return self._serve("fx_midrate", params)

    def daily_info(self, **params) -> pd.DataFrame:
        return self._serve("daily_info", params)

    def fut_daily(self, **params) -> pd.DataFrame:
        return self._serve("fut_daily", params)

    def opt_daily(self, **params) -> pd.DataFrame:
        return self._serve("opt_daily", params)

    def opt_factor(self, **params) -> pd.DataFrame:
        return self._serve("opt_factor", params)

    def fund_div(self, **params) -> pd.DataFrame:
        return self._serve("fund_div", params)

    def demo(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        if self.fail_times > 0:
            self.fail_times -= 1
            raise Exception("boom")
        _offset: int = params.get("offset", 0)
        _limit: int = params.get("limit", len(self.rows))
        return pd.DataFrame(self.rows[_offset : _offset + _limit], columns=["id", "part"])

    def trade_cal(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.tradecal

    def etf_index(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.etfindex

    def index_basic(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.indexbasic.get(params.get("market"), pd.DataFrame())

    def idx_factor_pro(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        if self.idxfactorpro.empty:
            return self.idxfactorpro
        return self.idxfactorpro[self.idxfactorpro["trade_date"] == params["trade_date"]]

    def fund_daily(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.funddaily

    def fund_adj(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.fundadj

    def etf_limit(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.etflimit

    def fund_factor_pro(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.fundfactorpro

    def etf_share_size(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.etfsharesize

    def etf_sh_cons(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.etfshcons

    def etf_sz_cons(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.etfszcons

    def etf_basic(self, **params) -> pd.DataFrame:
        self.calls.append(params)
        return self.etfbasic


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    # Retry/Jitter must not really sleep
    monkeypatch.setattr(time, "sleep", lambda _s: None)


@pytest.fixture
def api(monkeypatch):
    _api = FakeApi()
    monkeypatch.setattr("tushare.pro_api", lambda *_a, **_k: _api)
    return _api


@pytest.fixture
def session(api):
    return TushareSession(key="k", ttl_hours=1)


@pytest.fixture
def log_stream():
    return LogStream(name="test_tushare", console_verbose=False)
