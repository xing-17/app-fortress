import polars as pl
import pytest

from app.resource.source.tushare import TushareSource


@pytest.mark.parametrize(
    "name,method,key",
    [
        ("delta_stock_st_change", "st", "pub_date"),
        ("delta_stock_ipo", "new_share", "ipo_date"),
        ("delta_stock_rewards", "stk_rewards", "ann_date"),
    ],
)
def test_stock_window(name, method, key, monkeypatch, log_stream):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset(name)
    calls = []

    def call(self, method, params):
        if method == "stock_basic":
            return pl.DataFrame({"ts_code": ["A", "B"]}) if params["list_status"] == "L" else pl.DataFrame()
        calls.append((method, params))
        if method == "stk_rewards":
            return pl.DataFrame({"ann_date": ["20240101", "20240601"], "end_date": ["20231231"] * 2, "reward": [1, 2]})
        if method == "new_share":
            return pl.DataFrame({"ipo_date": [params["start_date"]], "issue_date": [None], "price": [1]})
        return pl.DataFrame({"pub_date": [params["pub_date"]], "imp_date": ["20240603"]})

    monkeypatch.setattr(type(dataset), "call", call)
    frame = dataset.transform(dataset.fetch({"start_date": "2024-06-01", "end_date": "20240601"}))
    expected = {
        "st": {"pub_date": "20240601"},
        "new_share": {"start_date": "20240601", "end_date": "20240601"},
        "stk_rewards": {"ts_code": "A,B"},
    }
    assert calls == [(method, {**expected[method], "fields": ",".join(dataset.origin)})]
    assert frame.schema[key] == pl.Date
    assert frame["date"].to_list() == ["2024-06-01"]
    monkeypatch.setattr(type(dataset), "call", lambda *args, **kwargs: pl.DataFrame())
    assert dataset.transform(dataset.fetch({key: "20240601"})).is_empty()


def test_stock_ipo_default_window_looks_back_20_days(monkeypatch, log_stream):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_ipo")
    assert dataset.lookback_days == 20
    calls = []

    def call(self, method, params):
        calls.append(params)
        return pl.DataFrame()

    monkeypatch.setattr(type(dataset), "call", call)
    dataset.fetch()
    assert len(calls) == 21
    assert all(p["start_date"] == p["end_date"] for p in calls)
    calls.clear()
    dataset.fetch({"start_date": "20240601", "end_date": "20240601"})
    assert len(calls) == 1


def test_stock_chips_history(monkeypatch, log_stream):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_chips")
    calls = []

    def call(self, method, params):
        if method == "trade_cal":
            return pl.DataFrame({"cal_date": ["20240604"]})
        if method == "stock_basic":
            if params["list_status"] == "P":
                return pl.DataFrame()
            if params["list_status"] == "D":
                return pl.DataFrame(
                    {"ts_code": ["A", "B"], "list_date": [None, None], "delist_date": ["20240604", "20200101"]}
                )
            return pl.DataFrame(
                {"ts_code": ["C", "D"], "list_date": ["20240604", "20250101"], "delist_date": [None, None]}
            )
        assert method == "cyq_perf"
        calls.append(params)
        return pl.DataFrame({"ts_code": [params["ts_code"]], "trade_date": ["20240604"], "winner_rate": [32]})

    monkeypatch.setattr(type(dataset), "call", call)
    frame = dataset.transform(dataset.fetch({"start_date": "2024-06-03", "end_date": "20240605"}))
    assert sorted(p["ts_code"] for p in calls) == ["A", "C"]
    assert all(p["start_date"] == "20240604" and p["end_date"] == "20240604" for p in calls)
    assert frame.schema["winner_rate"] == pl.Float64
    assert frame["date"].to_list() == ["2024-06-04"] * 2
    calls.clear()
    dataset.fetch({"ts_code": "A", "trade_date": "2024-06-04"})
    assert calls == [{"ts_code": "A", "trade_date": "20240604", "fields": ",".join(dataset.origin)}]


def test_stock_chips_closed_day_makes_no_stock_calls(monkeypatch, log_stream):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_chips")
    methods = []

    def call(self, method, params):
        methods.append(method)
        return pl.DataFrame()

    monkeypatch.setattr(type(dataset), "call", call)
    assert dataset.fetch({"trade_date": "20240608"}).is_empty()
    assert dataset.fetch({"start_date": "20240608", "end_date": "20240609"}).is_empty()
    assert methods == ["trade_cal", "trade_cal"]


def test_stock_chips_calendar_error_is_not_a_closed_day(monkeypatch, log_stream):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_chips")

    def call(self, method, params):
        raise RuntimeError("calendar down")

    monkeypatch.setattr(type(dataset), "call", call)
    with pytest.raises(RuntimeError, match="calendar down"):
        dataset.fetch({"trade_date": "20240604"})


def test_stock_chips_workers_share_limiter(monkeypatch, log_stream):
    from threading import Barrier

    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_chips")
    assert dataset.max_workers == 4
    assert dataset.rate_per_minute == 240
    barrier = Barrier(4, timeout=5)
    limiter = dataset._get_limiter()

    def fetch_once(self, params):
        barrier.wait()
        assert self._get_limiter() is limiter
        return pl.DataFrame({"ts_code": [params["ts_code"]]})

    monkeypatch.setattr(type(dataset), "_fetch_once", fetch_once)
    calls = [{"ts_code": code} for code in "ABCD"]
    assert dataset._fetch_each(calls, "stocks")["ts_code"].to_list() == list("ABCD")


@pytest.mark.parametrize(
    "name,method,count,extra",
    [
        ("delta_stock_dayline", "daily", 13, ["ah_vol", "ah_amount"]),
        ("delta_stock_adjfactor", "adj_factor", 3, ["adj_factor"]),
        ("delta_stock_basicindicator", "daily_basic", 19, ["limit_status"]),
    ],
)
def test_stock_market_daily(name, method, count, extra, log_stream, monkeypatch):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset(name)
    calls = []

    def call(self, method, params):
        calls.append((method, params["trade_date"]))
        fields = params["fields"].split(",")
        assert len(fields) == count and set(extra).issubset(fields)
        row = {k: ["1"] for k in fields}
        row.update(ts_code=["000001.SZ"], trade_date=[params["trade_date"]])
        return pl.DataFrame(row)

    monkeypatch.setattr(type(dataset), "call", call)
    frame = dataset.transform(dataset.fetch({"start_date": "20240603", "end_date": "20240604"}))
    assert calls == [(method, "20240603"), (method, "20240604")]
    assert frame["date"].to_list() == ["2024-06-03", "2024-06-04"]
    assert frame.schema["trade_date"] == pl.Date
    for field in dataset.origin[2:]:
        assert frame.schema[field] == (pl.Int64 if field == "limit_status" else pl.Float64)
    assert dataset.transform(pl.DataFrame()).is_empty()


def test_stock_limit_pagination(monkeypatch, log_stream, api):
    import pandas as pd

    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_limit")
    offsets = []

    def limit(**params):
        assert params["limit"] == 5800
        assert params["fields"] == "trade_date,ts_code,pre_close,up_limit,down_limit,asset_type,exchange"
        offsets.append(params["offset"])
        row = ["20240603", "A", "10", "11", "9", "STK", "SSE"]
        return pd.DataFrame([row] * (5800 if not params["offset"] else 1), columns=dataset.origin)

    monkeypatch.setattr(api, "stk_limit", limit, raising=False)
    frame = dataset.transform(dataset.fetch({"trade_date": "20240603"}))
    assert offsets == [0, 5800]
    assert frame.height == 5801
    assert frame["date"][0] == "2024-06-03"
    assert all(frame.schema[k] == pl.Float64 for k in ("pre_close", "up_limit", "down_limit"))


def test_stock_suspend_refresh(monkeypatch, log_stream):
    dataset = TushareSource(name="ts", key="k", log_stream=log_stream).dataset("delta_stock_suspend")
    days = []

    def call(self, method, params):
        assert method == "suspend_d"
        days.append(params["trade_date"])
        return pl.DataFrame({"trade_date": [days[-1]], "suspend_timing": [None], "suspend_type": ["R"]})

    monkeypatch.setattr(type(dataset), "call", call)
    frame = dataset.transform(dataset.fetch())
    assert len(days) == 2 and days[0] < days[1]
    assert frame.schema["suspend_timing"] == pl.String
    assert frame["suspend_timing"].null_count() == 2
    assert frame["date"].str.replace_all("-", "").to_list() == days
    assert dataset.transform(pl.DataFrame()).is_empty()
