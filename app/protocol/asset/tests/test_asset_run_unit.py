from __future__ import annotations

from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from app.protocol import (
    AssetLayout,
    AssetRead,
    AssetWrite,
    EventLevel,
    PartitionEvent,
    Run,
    RunStatus,
    WriteMode,
)
from app.protocol._common.protocol_json import load_rows

R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")
R3 = Run(run_id="20240203T000000Z-00000003")
DAYS = ["2024-01-01", "2024-01-02", "2024-02-03"]


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


@pytest.fixture
def writer(storage, layout):
    return AssetWrite(storage, layout, ["year"])


@pytest.fixture
def reader(storage, layout):
    return AssetRead(storage, layout, ["year"])


def _frame(year="2023", values=(1, 2)):
    return pl.DataFrame({"year": [year] * len(values), "value": list(values)})


def _note(code="note", level=EventLevel.INFO, message=""):
    return PartitionEvent(level=level, code=code, message=message)


def _run_to_success(writer, run, df=None, owner="node-1", mode=WriteMode.APPEND):
    writer.start_run(run, owner, mode)
    healths = writer.write(_frame() if df is None else df, run, mode)
    return writer.finish_run(run, healths)


class TestCountDuplicateRows:
    @pytest.mark.parametrize(
        ("frame", "expected"),
        [
            (pl.DataFrame({"a": [1]}), 0),
            (pl.DataFrame({"a": [1, 2, 3]}), 0),
            (pl.DataFrame({"a": [1, 1, 2]}), 2),
            (pl.DataFrame({"a": [1, 1, 1], "b": ["x", "x", "x"]}), 3),
            (pl.DataFrame({"a": [1, 1, 2], "b": ["x", "y", "x"]}), 0),
            (pl.DataFrame({"a": [None, None, 1]}), 2),
        ],
    )
    def test_counts_rows_that_have_a_twin(self, frame, expected):
        assert AssetWrite._count_duplicate_rows(frame) == expected == int(frame.is_duplicated().sum())


class TestStart:
    def test_records_a_running_run(self, writer, reader):
        before = datetime.now(timezone.utc)
        record = writer.start_run(R1, "node-1", WriteMode.OVERWRITE)
        assert reader.read_run(R1.run_id) == record
        assert (record.run_id, record.owner, record.status) == (R1.run_id, "node-1", RunStatus.RUNNING)
        assert record.mode == WriteMode.OVERWRITE
        assert record.started_at >= before
        assert (record.finished_at, record.error, record.file_count, record.row_count) == (None, "", 0, 0)

    def test_the_record_is_one_flat_row_in_the_day_of_the_run(self, writer, storage, layout):
        writer.start_run(R1, "node-1", "append")
        rows = load_rows(storage.get(layout.run_location(R1.run_id)))
        assert len(rows) == 1
        assert layout.run_location(R1.run_id).endswith(f"/runs/date=2024-01-01/{R1.run_id}.json")
        assert set(rows[0]) == {
            "run_id",
            "owner",
            "status",
            "mode",
            "started_at",
            "finished_at",
            "error",
            "file_count",
            "row_count",
        }

    def test_the_owner_is_required(self, writer, storage):
        with pytest.raises(ValueError):
            writer.start_run(R1, "", WriteMode.APPEND)
        assert storage.list_objects("") == []

    def test_events_may_be_given_at_the_start(self, writer, reader):
        writer.start_run(R1, "node-1", "append", events=[_note("first")])
        assert [e.code for e in reader.read_events(R1.run_id)] == ["first"]

    def test_a_run_without_events_has_no_events_object(self, writer, storage, layout):
        writer.start_run(R1, "node-1", "append")
        assert not storage.exists(layout.events_location(R1.run_id))


class TestFinish:
    def test_records_success_with_the_counts(self, writer, reader):
        record = _run_to_success(writer, R1, pl.DataFrame({"year": ["2023", "2024"], "value": [1, 2]}))
        assert reader.read_run(R1.run_id) == record
        assert record.status is RunStatus.SUCCESS
        assert (record.file_count, record.row_count) == (2, 2)
        assert record.finished_at is not None
        assert record.error == ""

    def test_lists_the_files_of_the_run(self, writer, reader):
        _run_to_success(writer, R1, pl.DataFrame({"year": ["2023", "2024"], "value": [1, 2]}))
        files = reader.read_files(R1.run_id)
        assert [f.partition for f in files] == ["year=2023", "year=2024"]
        assert [f.location for f in files] == reader.list_files()
        assert all(f.run_id == R1.run_id and f.rows == 1 and f.bytes > 0 for f in files)

    def test_an_unpartitioned_file_has_an_empty_partition(self, storage, layout):
        writer = AssetWrite(storage, layout)
        _run_to_success(writer, R1, pl.DataFrame({"value": [1]}))
        assert [f.partition for f in AssetRead(storage, layout).read_files(R1.run_id)] == [""]

    def test_a_run_without_files_writes_an_empty_array(self, writer, reader, storage, layout):
        record = _run_to_success(writer, R1, _frame(values=()))
        assert (record.status, record.file_count, record.row_count) == (RunStatus.SUCCESS, 0, 0)
        assert load_rows(storage.get(layout.files_location(R1.run_id))) == []
        assert reader.read_files(R1.run_id) == []
        assert reader.list_files() == []

    def test_a_clean_run_has_no_events_object(self, writer, storage, layout):
        _run_to_success(writer, R1, _frame(values=(1, 2, 3)))
        assert not storage.exists(layout.events_location(R1.run_id))

    def test_duplicate_rows_are_recorded_with_their_partition(self, writer, reader):
        _run_to_success(writer, R1, _frame(values=(1, 1, 2)))
        (event,) = reader.read_events(R1.run_id)
        assert (event.code, event.level, event.partition) == ("duplicate_rows", EventLevel.WARNING, "year=2023")
        assert "2 of 3" in event.message

    def test_all_null_columns_are_recorded(self, writer, reader):
        frame = pl.DataFrame({"year": ["2023"] * 2, "value": [1, 2], "x": [None, None], "y": [None, None]})
        _run_to_success(writer, R1, frame)
        (event,) = reader.read_events(R1.run_id)
        assert (event.code, event.level) == ("all_null_columns", EventLevel.WARNING)
        assert "x, y" in event.message

    def test_overwrite_records_no_event(self, writer, reader):
        _run_to_success(writer, R1)
        _run_to_success(writer, R2, _frame(values=(5, 6)), mode=WriteMode.OVERWRITE)
        assert reader.read_events(R2.run_id) == []

    def test_events_of_the_start_come_before_those_of_the_end(self, writer, reader):
        writer.start_run(R1, "node-1", "append", events=[_note("first")])
        healths = writer.write(_frame(values=(1, 1)), R1)
        writer.finish_run(R1, healths, events=[_note("last")])
        assert [e.code for e in reader.read_events(R1.run_id)] == ["first", "duplicate_rows", "last"]

    def test_events_are_one_flat_row_each(self, writer, storage, layout):
        writer.start_run(R1, "node-1", "append", events=[_note("first", message="m")])
        rows = load_rows(storage.get(layout.events_location(R1.run_id)))
        assert rows == [
            {
                "run_id": R1.run_id,
                "partition": "",
                "ts": rows[0]["ts"],
                "level": "info",
                "code": "first",
                "message": "m",
            }
        ]

    def test_a_run_that_was_not_started_cannot_finish(self, writer):
        with pytest.raises(ValueError, match="not started"):
            writer.finish_run(R1, [])


class TestFail:
    def test_records_the_failure_and_its_reason(self, writer, reader):
        writer.start_run(R1, "node-1", "append")
        record = writer.fail_run(R1, "boom 中文")
        assert reader.read_run(R1.run_id) == record
        assert (record.status, record.error) == (RunStatus.FAILED, "boom 中文")
        assert record.finished_at is not None

    def test_the_owner_and_start_survive(self, writer):
        started = writer.start_run(R1, "node-1", WriteMode.OVERWRITE)
        failed = writer.fail_run(R1, "boom")
        assert (failed.owner, failed.mode, failed.started_at) == ("node-1", WriteMode.OVERWRITE, started.started_at)

    def test_events_are_added_to_the_ones_of_the_start(self, writer, reader):
        writer.start_run(R1, "node-1", "append", events=[_note("first")])
        writer.fail_run(R1, "boom", events=[_note("why", EventLevel.ERROR, "upstream down")])
        assert [e.code for e in reader.read_events(R1.run_id)] == ["first", "why"]

    def test_no_file_list_is_written(self, writer, reader, storage, layout):
        writer.start_run(R1, "node-1", "append")
        writer.write(_frame(), R1)
        writer.fail_run(R1, "boom")
        assert not storage.exists(layout.files_location(R1.run_id))
        assert reader.read_files(R1.run_id) == []

    def test_the_error_is_required(self, writer, reader):
        writer.start_run(R1, "node-1", "append")
        with pytest.raises(ValueError, match="error"):
            writer.fail_run(R1, "")
        assert reader.read_run(R1.run_id).status is RunStatus.RUNNING

    def test_a_run_that_was_not_started_cannot_fail(self, writer):
        with pytest.raises(ValueError, match="not started"):
            writer.fail_run(R1, "boom")


class TestRedrive:
    def test_a_failed_run_started_again_runs_again(self, writer, reader):
        writer.start_run(R1, "node-1", "append")
        writer.fail_run(R1, "boom")
        record = writer.start_run(R1, "node-2", "append")
        assert (record.status, record.error, record.owner) == (RunStatus.RUNNING, "", "node-2")
        assert reader.read_run(R1.run_id) == record

    def test_the_leftovers_of_the_earlier_attempt_are_dropped(self, writer, reader):
        _run_to_success(writer, R1, _frame(values=(1, 1)))
        assert reader.read_files(R1.run_id) and reader.read_events(R1.run_id)
        writer.start_run(R1, "node-1", "append")
        assert reader.read_files(R1.run_id) == []
        assert reader.read_events(R1.run_id) == []

    def test_a_successful_run_may_be_redriven_and_the_final_state_wins(self, writer, reader):
        _run_to_success(writer, R1, _frame(values=(1, 2)))
        record = _run_to_success(writer, R1, _frame(values=(9,)))
        assert (record.status, record.file_count, record.row_count) == (RunStatus.SUCCESS, 1, 1)
        assert reader.read()["value"].to_list() == [9]
        assert [f.rows for f in reader.read_files(R1.run_id)] == [1]


class TestListing:
    def test_list_runs_returns_the_records_only_oldest_first(self, writer, reader):
        _run_to_success(writer, R3, _frame(values=(1, 1)))
        _run_to_success(writer, R1)
        writer.start_run(R2, "node-1", "append")
        runs = reader.list_runs(DAYS)
        assert [r.run_id for r in runs] == [R1.run_id, R2.run_id, R3.run_id]
        assert [r.status for r in runs] == [RunStatus.SUCCESS, RunStatus.RUNNING, RunStatus.SUCCESS]

    def test_list_runs_reads_only_the_given_days(self, writer, reader):
        _run_to_success(writer, R1)
        _run_to_success(writer, R3)
        assert [r.run_id for r in reader.list_runs(["2024-02-03"])] == [R3.run_id]
        assert [r.run_id for r in reader.list_runs(["2024-01-01"])] == [R1.run_id]
        assert reader.list_runs(["2023-12-31"]) == []

    def test_the_default_is_the_last_seven_days(self, writer, reader):
        now = datetime.now(timezone.utc)
        recent = Run.new(now - timedelta(days=6))
        current = Run.new(now)
        old = Run.new(now - timedelta(days=8))
        for run in (old, recent, current):
            writer.start_run(run, "node-1", "append")
        assert [r.run_id for r in reader.list_runs()] == [recent.run_id, current.run_id]

    def test_list_running_keeps_the_running_ones_of_the_owner(self, writer, reader):
        writer.start_run(R1, "node-1", "append")
        writer.start_run(R2, "node-2", "append")
        _run_to_success(writer, R3, owner="node-1")
        assert [r.run_id for r in reader.list_running(DAYS)] == [R1.run_id, R2.run_id]
        assert [r.run_id for r in reader.list_running(DAYS, owner="node-1")] == [R1.run_id]
        assert reader.list_running(DAYS, owner="node-3") == []

    def test_an_unknown_run_reads_as_none(self, reader):
        assert reader.read_run(R1.run_id) is None
        assert reader.read_files(R1.run_id) == []
        assert reader.read_events(R1.run_id) == []


class TestFailInterrupted:
    def test_fails_the_running_runs_of_the_owner(self, writer, reader):
        writer.start_run(R1, "node-1", "append")
        writer.start_run(R2, "node-2", "append")
        failed = writer.fail_interrupted("node-1", DAYS)
        assert [r.run_id for r in failed] == [R1.run_id]
        record = reader.read_run(R1.run_id)
        assert (record.status, record.error) == (RunStatus.FAILED, "interrupted")
        assert record.finished_at is not None
        assert reader.read_run(R2.run_id).status is RunStatus.RUNNING

    def test_finished_runs_are_left_alone(self, writer, reader):
        done = _run_to_success(writer, R1)
        writer.start_run(R2, "node-1", "append")
        writer.fail_run(R2, "boom")
        assert writer.fail_interrupted("node-1", DAYS) == []
        assert reader.read_run(R1.run_id) == done
        assert reader.read_run(R2.run_id).error == "boom"

    def test_leftover_files_are_not_touched(self, writer, reader, storage):
        writer.start_run(R1, "node-1", "append")
        writer.write(_frame(), R1)
        before = reader.list_files()
        writer.fail_interrupted("node-1", DAYS)
        assert reader.list_files() == before

    def test_the_default_days_are_the_last_seven(self, writer, reader):
        now = datetime.now(timezone.utc)
        recent = Run.new(now)
        old = Run.new(now - timedelta(days=8))
        writer.start_run(recent, "node-1", "append")
        writer.start_run(old, "node-1", "append")
        assert [r.run_id for r in writer.fail_interrupted("node-1")] == [recent.run_id]
        assert reader.read_run(old.run_id).status is RunStatus.RUNNING

    def test_nothing_to_fail(self, writer):
        assert writer.fail_interrupted("node-1", DAYS) == []

    def test_an_interrupted_run_can_be_started_again(self, writer, reader):
        writer.start_run(R1, "node-1", "append")
        writer.fail_interrupted("node-1", DAYS)
        writer.start_run(R1, "node-1", "append")
        assert reader.read_run(R1.run_id).status is RunStatus.RUNNING
