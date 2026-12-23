from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import ClassVar
from zoneinfo import ZoneInfo

import pandas as pd
import polars as pl
import pytest

from app.internal.util.clock import IClock
from app.internal.util.timezone import ITimezone
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset, TushareDeltaDataset
from app.resource.source.tushare.ratelimiter import RateLimiter


class DemoDataset(TushareDataset):
    name: ClassVar[str] = "demo"
    partitions: ClassVar[list[str]] = ["part"]
    method: ClassVar[str] = "demo"
    paginate: ClassVar[Paginate] = Paginate(page_size=2, end_page=5)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return df


class DemoDeltaDataset(TushareDeltaDataset):
    name: ClassVar[str] = "delta_demo"
    partitions: ClassVar[list[str]] = ["part"]
    origin: ClassVar[list[str]] = ["id", "part"]
    method: ClassVar[str] = "demo"
    paginate: ClassVar[Paginate] = Paginate(page_size=2, end_page=5)

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return df


@pytest.fixture
def delta(session, log_stream):
    return DemoDeltaDataset(
        session=session,
        log_stream=log_stream,
    )


@pytest.fixture
def dataset(session, log_stream):
    return DemoDataset(
        session=session,
        log_stream=log_stream,
    )


class TestDatasetCall:
    def test_single_short_page_stops_after_one_call(self, dataset, api):
        api.rows = [(1, "a")]
        _df = dataset.fetch()
        assert _df.height == 1
        assert len(api.calls) == 1

    def test_pages_are_concatenated_until_a_short_page(self, dataset, api):
        api.rows = [(i, "a") for i in range(5)]
        _df = dataset.fetch()
        assert _df["id"].to_list() == [0, 1, 2, 3, 4]
        assert [(c["limit"], c["offset"]) for c in api.calls] == [(2, 0), (2, 2), (2, 4)]

    def test_exact_multiple_of_page_size_ends_on_empty_page(self, dataset, api):
        api.rows = [(i, "a") for i in range(4)]
        _df = dataset.fetch()
        assert _df.height == 4
        assert len(api.calls) == 3

    def test_stops_at_end_page(self, dataset, api):
        api.rows = [(i, "a") for i in range(100)]
        _df = dataset.fetch()
        assert _df.height == 10  # page_size 2 * end_page 5
        assert len(api.calls) == 5

    def test_empty_result_is_an_empty_frame(self, dataset, api):
        _df = dataset.fetch()
        assert _df.is_empty()

    def test_params_are_forwarded_without_mutating_the_caller_dict(self, dataset, api):
        api.rows = [(1, "a")]
        _params = {"ts_code": "000001.SZ"}
        dataset.fetch(params=_params)
        assert api.calls[0]["ts_code"] == "000001.SZ"
        assert _params == {"ts_code": "000001.SZ"}

    def test_unknown_method_raises(self, dataset):
        with pytest.raises(ValueError, match="not found"):
            dataset.call("no_such_method", {})


class TestDatasetRetry:
    def test_transient_error_is_retried(self, dataset, api):
        api.rows = [(1, "a")]
        api.fail_times = 1
        assert dataset.fetch().height == 1
        assert len(api.calls) == 2

    def test_persistent_error_is_raised_after_retries(self, dataset, api):
        api.fail_times = 99
        with pytest.raises(Exception, match="boom"):
            dataset.fetch()
        assert len(api.calls) == 4  # first call + max_retries(3)


class TestColumnHelpers:
    def test_format_date_value_parses_yyyymmdd(self, dataset):
        _df = dataset._col_format_date_value(pl.DataFrame({"d": ["20240102"]}), cols=["d", "absent"])
        assert _df.schema["d"] == pl.Date
        assert _df["d"][0].isoformat() == "2024-01-02"

    def test_ensure_bool_casts_int_flags(self, dataset):
        _df = dataset._col_ensure_bool_columns(pl.DataFrame({"f": [0, 1]}), cols=["f"])
        assert _df["f"].to_list() == [False, True]

    def test_ensure_float_casts_ints(self, dataset):
        _df = dataset._col_ensure_float_columns(pl.DataFrame({"x": [1, 2]}), cols=["x"])
        assert _df.schema["x"] == pl.Float64

    def test_dash_to_null_lets_the_float_cast_pass(self, dataset):
        _df = pl.DataFrame({"x": ["15", "-", " - "], "y": [1.5, 2.0, 3.0]})
        _df = dataset._col_dash_to_null(_df, cols=["x", "y", "absent"])
        _df = dataset._col_ensure_float_columns(_df, cols=["x", "y"])
        assert _df["x"].to_list() == [15.0, None, None]
        assert _df["y"].to_list() == [1.5, 2.0, 3.0]

    def test_dash_to_null_leaves_other_text_to_fail_the_cast(self, dataset):
        _df = dataset._col_dash_to_null(pl.DataFrame({"x": ["15", "n/a"]}), cols=["x"])
        with pytest.raises(pl.exceptions.InvalidOperationError):
            dataset._col_ensure_float_columns(_df, cols=["x"])

    def test_add_snapshotdate_adds_one_constant_column(self, dataset):
        _df = dataset._col_add_snapshotdate(pl.DataFrame({"x": [1, 2]}))
        assert _df["snapshotdate"].n_unique() == 1

    def test_add_snapshotdate_keeps_empty_frame_empty(self, dataset):
        assert dataset._col_add_snapshotdate(pl.DataFrame()).is_empty()

    def test_add_snapshotdate_is_dated_in_china_time(self, dataset, monkeypatch):
        # 17:00 UTC on the 10th is already the 11th in Shanghai
        _now = datetime(2026, 11, 10, 17, 0, tzinfo=ZoneInfo("UTC"))
        monkeypatch.setattr(
            IClock, "current", staticmethod(lambda timezone=None: _now.astimezone(ITimezone.resolve(timezone)))
        )
        assert dataset._col_add_snapshotdate(pl.DataFrame({"x": [1]}))["snapshotdate"][0] == "2026-11-11"

    def test_add_date_is_the_trade_date_not_the_run_day(self, dataset, monkeypatch):
        _now = datetime(2026, 11, 10, 17, 0, tzinfo=ZoneInfo("UTC"))
        monkeypatch.setattr(
            IClock,
            "current",
            staticmethod(lambda timezone=None: _now.astimezone(ITimezone.resolve(timezone))),
        )
        _df = dataset._col_format_date_value(pl.DataFrame({"trade_date": ["20260601", "20260602"]}), ["trade_date"])
        assert dataset._col_add_date(_df)["date"].to_list() == ["2026-06-01", "2026-06-02"]

    def test_add_date_keeps_empty_frame_empty(self, dataset):
        assert dataset._col_add_date(pl.DataFrame()).is_empty()


class TestDeltaFetch:
    @pytest.fixture(autouse=True)
    def _shanghai_morning(self, monkeypatch):
        # 17:00 UTC on the 10th is the 11th in Shanghai
        _now = datetime(2026, 11, 10, 17, 0, tzinfo=ZoneInfo("UTC"))
        monkeypatch.setattr(
            IClock, "current", staticmethod(lambda timezone=None: _now.astimezone(ITimezone.resolve(timezone)))
        )

    def test_default_window_is_today_in_china_time(self, delta, api):
        delta.fetch()
        assert [_c["trade_date"] for _c in api.calls] == ["20261111"]
        assert all("start_date" not in _c and "end_date" not in _c for _c in api.calls)

    def test_lookback_days_sets_the_window(self, delta, api, monkeypatch):
        monkeypatch.setattr(DemoDeltaDataset, "lookback_days", 1)
        delta.fetch()
        assert [_c["trade_date"] for _c in api.calls] == ["20261110", "20261111"]

    def test_a_window_is_one_call_per_day_both_ends_included(self, delta, api):
        delta.fetch({"start_date": "2026-12-30", "end_date": "20270101"})
        assert [_c["trade_date"] for _c in api.calls] == ["20261230", "20261231", "20270101"]
        assert all("start_date" not in _c and "end_date" not in _c for _c in api.calls)

    def test_only_an_end_date_is_that_one_day(self, delta, api):
        delta.fetch({"end_date": "20200101"})
        assert [_c["trade_date"] for _c in api.calls] == ["20200101"]

    def test_only_a_start_date_runs_to_today(self, delta, api):
        delta.fetch({"start_date": "20261109"})
        assert [_c["trade_date"] for _c in api.calls] == ["20261109", "20261110", "20261111"]

    def test_a_start_after_the_end_is_rejected_before_any_call(self, delta, api):
        with pytest.raises(ValueError, match="start_date"):
            delta.fetch({"start_date": "20200102", "end_date": "20200101"})
        assert api.calls == []

    @pytest.mark.parametrize("given", ["2020-01-01", "20200101", 20200101])
    def test_a_given_day_is_one_call_as_yyyymmdd(self, delta, api, given):
        delta.fetch({"trade_date": given})
        assert [_c["trade_date"] for _c in api.calls] == ["20200101"]
        assert all("start_date" not in _c and "end_date" not in _c for _c in api.calls)

    def test_other_params_go_to_every_call(self, delta, api):
        delta.fetch({"ts_code": "510330.SH", "start_date": "20200101", "end_date": "20200102"})
        assert [_c["ts_code"] for _c in api.calls] == ["510330.SH"] * 2

    def test_fields_default_to_origin_and_can_be_given(self, delta, api):
        delta.fetch()
        assert api.calls[-1]["fields"] == "id,part"
        delta.fetch({"fields": "id"})
        assert api.calls[-1]["fields"] == "id"

    def test_the_days_are_concatenated(self, delta, api):
        api.rows = [(1, "a")]
        _df = delta.fetch({"start_date": "20200101", "end_date": "20200103"})
        assert _df.height == 3

    def test_no_data_on_any_day_is_an_empty_frame(self, delta, api):
        assert delta.fetch({"start_date": "20200101", "end_date": "20200103"}).is_empty()

    def test_the_day_param_can_be_renamed(self, session, log_stream, api):
        class _ByDate(DemoDeltaDataset):
            date_param: ClassVar[str] = "date"

        _dataset = _ByDate(session=session, log_stream=log_stream)
        _dataset.fetch({"start_date": "20200101", "end_date": "20200102"})
        assert [_c["date"] for _c in api.calls] == ["20200101", "20200102"]
        assert all("trade_date" not in _c for _c in api.calls)

    def test_a_dataset_with_a_code_list_is_one_call_per_code_with_the_window(self, session, log_stream, api):
        class _ByCode(DemoDeltaDataset):
            code_list: ClassVar[tuple[str, dict[str, str]] | None] = ("etf_basic", {"exchange": "SH"})
            paginate: ClassVar[Paginate] = Paginate(page_size=10, end_page=5)

        api.etfbasic = pd.DataFrame({"ts_code": ["510050.SH", "517030.SH"]})
        _dataset = _ByCode(session=session, log_stream=log_stream)
        _dataset.fetch({"start_date": "20200101", "end_date": "20200102"})
        assert api.calls[0] == {"exchange": "SH", "fields": "ts_code", "limit": 10, "offset": 0}
        assert [(_c["ts_code"], _c["start_date"], _c["end_date"]) for _c in api.calls[1:]] == [
            ("510050.SH", "20200101", "20200102"),
            ("517030.SH", "20200101", "20200102"),
        ]

    def test_a_given_code_skips_the_code_list(self, session, log_stream, api):
        class _ByCode(DemoDeltaDataset):
            code_list: ClassVar[tuple[str, dict[str, str]] | None] = ("etf_basic", {"exchange": "SH"})

        _dataset = _ByCode(session=session, log_stream=log_stream)
        _dataset.fetch({"ts_code": "510050.SH"})
        assert [_c["ts_code"] for _c in api.calls] == ["510050.SH"]

    def test_trading_days_only_is_off_by_default(self, session, log_stream, api):
        class _ByCode(DemoDeltaDataset):
            code_list: ClassVar[tuple[str, dict[str, str]] | None] = ("etf_basic", {"exchange": "SH"})

        api.etfbasic = pd.DataFrame({"ts_code": ["510050.SH"]})
        _ByCode(session=session, log_stream=log_stream).fetch({"trade_date": "20200104"})
        assert all(_c.get("exchange") != "SSE" for _c in api.calls)

    def test_no_codes_is_an_empty_frame(self, session, log_stream, api):
        class _ByCode(DemoDeltaDataset):
            code_list: ClassVar[tuple[str, dict[str, str]] | None] = ("etf_basic", {"exchange": "SH"})

        assert _ByCode(session=session, log_stream=log_stream).fetch().is_empty()


class TestDateParams:
    @pytest.mark.parametrize("given", ["2026-12-20", "20261220", 20261220])
    def test_date_params_are_sent_as_yyyymmdd(self, dataset, api, given):
        dataset.fetch({"start_date": given, "trade_date": given, "pub_date": given})
        _call = api.calls[-1]
        assert (_call["start_date"], _call["trade_date"], _call["pub_date"]) == ("20261220",) * 3

    def test_the_caller_dict_is_not_changed(self, dataset, api):
        _given = {"start_date": "2026-12-20"}
        dataset.fetch(_given)
        assert _given == {"start_date": "2026-12-20"}

    def test_other_params_are_left_alone(self, dataset, api):
        dataset.fetch({"ts_code": "2026-12-20"})
        assert api.calls[-1]["ts_code"] == "2026-12-20"

    @pytest.mark.parametrize("given", ["2026/12/20", "tomorrow", ""])
    def test_a_malformed_date_is_rejected_before_the_call(self, dataset, api, given):
        with pytest.raises(ValueError, match="start_date"):
            dataset.fetch({"start_date": given})
        assert api.calls == []

    def test_delta_default_window_goes_through_the_same_path(self, delta, api):
        delta.fetch({"end_date": "2026-12-20"})
        assert api.calls[-1]["trade_date"] == "20261220"


class _ParallelByCode(DemoDeltaDataset):
    code_list: ClassVar[tuple[str, dict[str, str]] | None] = ("etf_basic", {"exchange": "SH"})
    max_workers: ClassVar[int] = 3
    paginate: ClassVar[Paginate] = Paginate(page_size=100, end_page=5)


class TestParallelFetch:
    def test_results_keep_the_order_of_the_codes_however_the_threads_end(self, session, log_stream, api, monkeypatch):
        api.etfbasic = pd.DataFrame({"ts_code": ["A", "B", "C"]})
        _gate = threading.Event()

        def _once(self, params):
            if params["ts_code"] == "A":
                assert _gate.wait(5)
            else:
                _gate.set()
            return pl.DataFrame({"code": [params["ts_code"]]})

        monkeypatch.setattr(_ParallelByCode, "_fetch_once", _once)
        _df = _ParallelByCode(session=session, log_stream=log_stream).fetch()
        assert _df["code"].to_list() == ["A", "B", "C"]

    def test_every_code_is_called_once(self, session, log_stream, api):
        api.etfbasic = pd.DataFrame({"ts_code": [f"{_i}.SH" for _i in range(7)]})
        api.rows = [(1, "a")]
        _df = _ParallelByCode(session=session, log_stream=log_stream).fetch()
        assert _df.height == 7
        assert sorted(_c["ts_code"] for _c in api.calls[1:]) == sorted(f"{_i}.SH" for _i in range(7))

    def test_a_failed_code_fails_the_fetch(self, session, log_stream, api):
        api.etfbasic = pd.DataFrame({"ts_code": ["A", "B", "C", "D"]})
        _dataset = _ParallelByCode(session=session, log_stream=log_stream)
        api.fail_times = 0

        def _boom(**params):
            if params.get("ts_code") == "B":
                raise ValueError("boom B")
            return pd.DataFrame({"id": [1], "part": ["a"]})

        api.demo = _boom
        with pytest.raises(ValueError, match="boom B"):
            _dataset.fetch()

    def test_one_worker_stays_serial_in_order(self, session, log_stream, api):
        api.etfbasic = pd.DataFrame({"ts_code": ["A", "B", "C"]})

        class _Serial(_ParallelByCode):
            max_workers: ClassVar[int] = 1

        _Serial(session=session, log_stream=log_stream).fetch()
        assert [_c["ts_code"] for _c in api.calls[1:]] == ["A", "B", "C"]


class TestRateLimit:
    def test_the_slots_are_spaced_by_the_rate(self, monkeypatch):
        _slept: list[float] = []
        monkeypatch.setattr(time, "monotonic", lambda: 100.0)
        monkeypatch.setattr(time, "sleep", _slept.append)
        _limiter = RateLimiter(per_minute=60)
        for _ in range(3):
            _limiter.acquire()
        assert _slept == [1.0, 2.0]

    def test_a_rate_below_one_is_rejected(self):
        with pytest.raises(ValueError, match="per_minute"):
            RateLimiter(per_minute=0)

    def test_every_api_call_takes_a_slot_and_the_sleeps_are_off(self, session, log_stream, api, monkeypatch):
        _slots: list[int] = []
        monkeypatch.setattr(RateLimiter, "acquire", lambda self: _slots.append(1))

        class _Limited(DemoDataset):
            rate_per_minute: ClassVar[int | None] = 600

        _slept: list[float] = []
        monkeypatch.setattr(time, "sleep", _slept.append)
        api.rows = [(i, "a") for i in range(5)]
        _Limited(session=session, log_stream=log_stream).fetch()
        assert len(_slots) == len(api.calls) == 3
        assert _slept == []

    def test_no_rate_no_limiter(self, dataset):
        assert dataset._get_limiter() is None

    def test_one_limiter_per_dataset_instance(self, session, log_stream):
        class _Limited(DemoDataset):
            rate_per_minute: ClassVar[int | None] = 600

        _dataset = _Limited(session=session, log_stream=log_stream)
        assert _dataset._get_limiter() is _dataset._get_limiter()

    def test_the_basket_datasets_run_four_threads_at_400_a_minute(self):
        from app.resource.source.tushare.datasets.delta_etf_shbasket import DeltaETFShbasket
        from app.resource.source.tushare.datasets.delta_etf_szbasket import DeltaETFSzbasket

        for _cls in (DeltaETFShbasket, DeltaETFSzbasket):
            assert (_cls.max_workers, _cls.rate_per_minute) == (4, 400)


class _Collect(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(f"{record.levelname} {record.getMessage()}")
