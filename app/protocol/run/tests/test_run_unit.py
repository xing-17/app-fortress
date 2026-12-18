from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.protocol import Run

RUN = "20240102T030405Z-0a1b2c3d"


class TestRun:
    def test_datetime_and_month_come_from_the_run_id(self):
        run = Run(run_id=RUN)
        assert run.run_datetime == datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        assert run.month == "2024-01"

    def test_malformed_id_is_rejected(self):
        with pytest.raises(ValueError):
            Run(run_id="x")

    def test_new_uses_the_given_time(self):
        run = Run.new(datetime(2024, 5, 6, 7, 8, 9, tzinfo=timezone.utc))
        assert run.run_id.startswith("20240506T070809Z-")

    def test_month_is_the_utc_month(self):
        assert Run(run_id="20240131T235959Z-0a1b2c3d").month == "2024-01"

    def test_properties_are_not_exported(self):
        assert Run(run_id=RUN).to_dict() == {"run_id": RUN}

    def test_is_frozen(self):
        with pytest.raises(Exception):
            Run(run_id=RUN).run_id = "x"

    def test_the_old_date_and_time_are_gone(self):
        run = Run(run_id=RUN)
        assert not hasattr(run, "run_date")
        assert not hasattr(run, "run_time")


class TestRunId:
    def test_format(self):
        run_id = Run.new(datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)).run_id
        assert run_id.startswith("20240102T030405Z-")
        assert len(run_id) == len("20240102T030405Z-") + 8

    def test_aware_time_is_converted_to_utc(self):
        local = datetime(2024, 1, 2, 11, 4, 5, tzinfo=timezone(timedelta(hours=8)))
        assert Run.new(local).run_id.startswith("20240102T030405Z-")

    def test_naive_time_is_rejected(self):
        with pytest.raises(ValueError):
            Run.new(datetime(2024, 1, 2))

    def test_string_order_is_time_order(self):
        earlier = Run.new(datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)).run_id
        later = Run.new(datetime(2024, 1, 2, 3, 4, 6, tzinfo=timezone.utc)).run_id
        assert earlier < later

    def test_ids_in_the_same_second_differ(self):
        now = datetime(2024, 1, 2, tzinfo=timezone.utc)
        assert len({Run.new(now).run_id for _ in range(50)}) == 50

    @pytest.mark.parametrize(
        "value", ["", "x", "20240102T030405Z", "20240102T030405Z-xyz12345", "20240102T030405Z-0A1B2C3D", None]
    )
    def test_malformed_ids_are_rejected(self, value):
        with pytest.raises(ValueError):
            Run(run_id=value)
