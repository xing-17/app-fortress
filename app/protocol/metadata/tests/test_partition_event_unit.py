from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.protocol import EventLevel, PartitionEvent

TS = datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
RUN = "20240102T030405Z-0a1b2c3d"


class TestEvent:
    def test_defaults(self):
        event = PartitionEvent(level=EventLevel.INFO, code="x")
        assert (event.message, event.partition) == ("", "")
        assert event.ts.tzinfo is not None

    def test_empty_code_is_rejected(self):
        with pytest.raises(ValueError, match="code"):
            PartitionEvent(level=EventLevel.INFO, code="")

    def test_naive_time_is_rejected(self):
        with pytest.raises(ValueError, match="timezone"):
            PartitionEvent(level=EventLevel.INFO, code="x", ts=datetime(2024, 1, 1))

    def test_is_frozen(self):
        with pytest.raises(Exception):
            PartitionEvent(level=EventLevel.INFO, code="x").code = "y"

    def test_has_no_metrics(self):
        assert not hasattr(PartitionEvent(level=EventLevel.INFO, code="x"), "metrics")


class TestRow:
    def test_row_carries_the_run_and_the_partition(self):
        row = PartitionEvent(
            level=EventLevel.WARNING, code="x", message="m", partition="year=2024/month=12", ts=TS
        ).to_row(RUN)
        assert row == {
            "run_id": RUN,
            "partition": "year=2024/month=12",
            "ts": "2024-01-02T03:04:05.000000Z",
            "level": "warning",
            "code": "x",
            "message": "m",
        }

    def test_time_is_stored_in_utc(self):
        local = datetime(2024, 1, 2, 11, 4, 5, tzinfo=timezone(timedelta(hours=8)))
        assert (
            PartitionEvent(level=EventLevel.INFO, code="x", ts=local).to_row(RUN)["ts"] == "2024-01-02T03:04:05.000000Z"
        )

    def test_round_trips(self):
        event = PartitionEvent(level=EventLevel.ERROR, code="x", message="m", partition="year=1", ts=TS)
        assert PartitionEvent.from_row(event.to_row(RUN)) == event

    def test_null_text_becomes_empty(self):
        row = {"level": "info", "code": "x", "message": None, "partition": None, "ts": "2024-01-02T03:04:05.000000Z"}
        event = PartitionEvent.from_row(row)
        assert (event.message, event.partition) == ("", "")
