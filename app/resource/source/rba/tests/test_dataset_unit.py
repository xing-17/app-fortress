from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from app.internal.util.clock import IClock
from app.internal.util.timezone import ITimezone
from app.resource.source.rba.dataset import RBADataset


@pytest.fixture
def dataset(source):
    return source.dataset("g4_cpi_month")


@pytest.fixture
def frame():
    return pl.DataFrame({"date": ["2024-01-31", "2024-02-29"], "value": [1.0, 2.0]})


class TestFetch:
    def test_returns_fetched_frame(self, dataset, frame, monkeypatch):
        monkeypatch.setattr(RBADataset, "_request", lambda self: frame)
        assert dataset.fetch().equals(frame)

    def test_retries_until_request_succeeds(self, dataset, frame, monkeypatch):
        _calls: list[int] = []

        def _flaky(self):
            _calls.append(1)
            if len(_calls) < 2:
                raise ConnectionError("boom")
            return frame

        monkeypatch.setattr(RBADataset, "_request", _flaky)
        assert dataset.fetch().height == 2
        assert len(_calls) == 2


class TestTransform:
    def test_adds_snapshotdate(self, dataset, frame):
        assert "snapshotdate" in dataset.transform(frame).columns

    def test_snapshotdate_is_dated_in_utc(self, dataset, frame, monkeypatch):
        # 23:55 UTC on the 10th is already the 11th in Sydney
        _now = datetime(2026, 11, 10, 23, 55, tzinfo=ZoneInfo("UTC"))
        monkeypatch.setattr(
            IClock, "current", staticmethod(lambda timezone=None: _now.astimezone(ITimezone.resolve(timezone)))
        )
        assert dataset.transform(frame)["snapshotdate"].unique().to_list() == ["2026-11-10"]

    def test_empty_frame_is_returned_as_is(self, dataset):
        assert dataset.transform(pl.DataFrame()).is_empty()
