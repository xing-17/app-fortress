from __future__ import annotations

from datetime import datetime
from typing import ClassVar
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from app.internal.util.clock import IClock
from app.internal.util.timezone import ITimezone
from app.resource.accessory.paginate.paginate import Paginate
from app.resource.source.tushare.dataset import TushareDataset, TushareDeltaDataset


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

    def test_default_window_is_yesterday_to_today_in_china_time(self, delta, api):
        delta.fetch()
        assert (api.calls[-1]["start_date"], api.calls[-1]["end_date"]) == ("20261110", "20261111")

    def test_lookback_days_sets_the_window(self, delta, api, monkeypatch):
        monkeypatch.setattr(DemoDeltaDataset, "lookback_days", 0)
        delta.fetch()
        assert (api.calls[-1]["start_date"], api.calls[-1]["end_date"]) == ("20261111", "20261111")

    def test_given_dates_are_passed_as_they_are(self, delta, api):
        delta.fetch({"start_date": "20200101", "end_date": "20200101"})
        assert (api.calls[-1]["start_date"], api.calls[-1]["end_date"]) == ("20200101", "20200101")

    @pytest.mark.parametrize(
        "given", [{"start_date": "20200101"}, {"end_date": "20200101"}, {"trade_date": "20200101"}]
    )
    def test_a_given_date_key_switches_the_default_window_off(self, delta, api, given):
        delta.fetch(given)
        assert {"start_date", "end_date", "trade_date"} & set(api.calls[-1]) == set(given)

    def test_other_params_are_kept(self, delta, api):
        delta.fetch({"ts_code": "510330.SH"})
        assert api.calls[-1]["ts_code"] == "510330.SH"
        assert "start_date" in api.calls[-1]

    def test_fields_default_to_origin_and_can_be_given(self, delta, api):
        delta.fetch()
        assert api.calls[-1]["fields"] == "id,part"
        delta.fetch({"fields": "id"})
        assert api.calls[-1]["fields"] == "id"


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
        assert api.calls[-1]["end_date"] == "20261220"
