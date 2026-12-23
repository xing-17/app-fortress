from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.protocol import RunFile, RunRecord, RunStatus, WriteMode

RUN = "20240102T030405Z-0a1b2c3d"
START = datetime(2024, 1, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
END = datetime(2024, 1, 2, 3, 5, 0, tzinfo=timezone.utc)


def _record(**kwargs):
    base = dict(run_id=RUN, owner="node-1", status=RunStatus.RUNNING, mode=WriteMode.APPEND, started_at=START)
    base.update(kwargs)
    return RunRecord(**base)


class TestRunStatus:
    def test_values(self):
        assert [s.value for s in RunStatus] == ["running", "success", "failed"]


class TestRunRecord:
    def test_defaults(self):
        record = _record()
        assert (record.finished_at, record.error, record.file_count, record.row_count) == (None, "", 0, 0)

    def test_one_flat_row(self):
        (row,) = _record().to_rows()
        assert row == {
            "run_id": RUN,
            "owner": "node-1",
            "status": "running",
            "mode": "append",
            "started_at": "2024-01-02T03:04:05.000006Z",
            "finished_at": None,
            "error": "",
            "file_count": 0,
            "row_count": 0,
        }

    def test_round_trips(self):
        record = _record(status=RunStatus.SUCCESS, finished_at=END, file_count=2, row_count=9, mode=WriteMode.OVERWRITE)
        assert RunRecord.from_rows(record.to_rows()) == record

    def test_a_failed_record_round_trips_with_its_error(self):
        record = _record(status=RunStatus.FAILED, finished_at=END, error="boom 中文")
        assert RunRecord.from_rows(record.to_rows()) == record

    def test_exactly_one_row_is_expected(self):
        with pytest.raises(ValueError):
            RunRecord.from_rows([])
        with pytest.raises(ValueError):
            RunRecord.from_rows(_record().to_rows() * 2)

    def test_the_owner_is_required(self):
        with pytest.raises(ValueError, match="owner"):
            _record(owner="")

    def test_a_failed_run_needs_an_error(self):
        with pytest.raises(ValueError, match="error"):
            _record(status=RunStatus.FAILED, finished_at=END)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"status": RunStatus.RUNNING, "finished_at": END},
            {"status": RunStatus.SUCCESS},
        ],
    )
    def test_finished_at_is_set_exactly_when_the_run_stopped(self, kwargs):
        with pytest.raises(ValueError, match="finished_at"):
            _record(**kwargs)

    def test_times_need_a_timezone(self):
        with pytest.raises(ValueError, match="timezone"):
            _record(started_at=datetime(2024, 1, 2))

    def test_counts_cannot_be_negative(self):
        with pytest.raises(ValueError):
            _record(file_count=-1)

    def test_run_id_must_be_well_formed(self):
        with pytest.raises(ValueError):
            _record(run_id="x")


class TestRunFile:
    def test_round_trips(self):
        file = RunFile(run_id=RUN, location="a/b.parquet", partition="year=2024/month=12", rows=3, bytes=10)
        assert file.to_row() == {
            "run_id": RUN,
            "location": "a/b.parquet",
            "partition": "year=2024/month=12",
            "rows": 3,
            "bytes": 10,
        }
        assert RunFile.from_row(file.to_row()) == file

    def test_no_partition_is_an_empty_string(self):
        assert RunFile(run_id=RUN, location="a", rows=1, bytes=1).partition == ""
        row = {"run_id": RUN, "location": "a", "partition": None, "rows": 1, "bytes": 1}
        assert RunFile.from_row(row).partition == ""

    def test_counts_cannot_be_negative(self):
        with pytest.raises(ValueError):
            RunFile(run_id=RUN, location="a", rows=-1, bytes=1)

    def test_sources_are_stored_only_when_there_are_some(self):
        assert "sources" not in RunFile(run_id=RUN, location="a", rows=1, bytes=1).to_row()
        file = RunFile(run_id=RUN, location="a", rows=1, bytes=1, sources=("x=1/r.parquet", "x=2/r.parquet"))
        assert file.to_row()["sources"] == "x=1/r.parquet\nx=2/r.parquet"
        assert RunFile.from_row(file.to_row()) == file

    def test_a_row_without_sources_has_none(self):
        row = {"run_id": RUN, "location": "a", "partition": "", "rows": 1, "bytes": 1}
        assert RunFile.from_row(row).sources == ()
