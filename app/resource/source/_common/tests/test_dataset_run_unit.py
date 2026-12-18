from __future__ import annotations

from datetime import timedelta

import polars as pl
import pytest

from app.protocol.asset.asset_definition_history import AssetDefinitionHistory
from app.protocol.asset.asset_write import AssetWrite
from app.protocol.constant.constant import COLUMN_RUN_ID, EventLevel, WriteMode
from app.protocol.run.run import Run
from app.protocol.run.run_status import RunStatus
from app.resource.source._common.tests.fakes.base import FakeDataset
from app.resource.source._common.tests.fakes.ok.alpha import AlphaDataset

_OLD = "20250101T000000Z-aaaaaaaa"
_NEWER = "20250102T000000Z-bbbbbbbb"


@pytest.fixture
def alpha(bound_source):
    return bound_source.dataset("alpha")


def _record(dataset, run_id: str):
    return dataset.asset_read().read_run(run_id)


class TestRunSuccess:
    def test_run_returns_the_finished_record(self, alpha):
        _record_ = alpha.run()
        assert _record_.status == RunStatus.SUCCESS
        assert (_record_.owner, _record_.file_count, _record_.row_count) == ("node1", 1, 3)
        assert _record_.mode == WriteMode.OVERWRITE

    def test_record_is_stored_under_its_run_id(self, alpha):
        _record_ = alpha.run()
        assert _record(alpha, _record_.run_id) == _record_

    def test_data_is_readable_with_the_run_id_column(self, alpha):
        _record_ = alpha.run()
        _df = alpha.asset_read().read()
        assert _df["a"].to_list() == [1, 2, 3]
        assert _df["b"].to_list() == [2, 4, 6]
        assert set(_df[COLUMN_RUN_ID].to_list()) == {_record_.run_id}

    def test_definition_carries_the_dataset_identity(self, alpha):
        alpha.run()
        _history = AssetDefinitionHistory(alpha.storage, alpha._layout())
        _definition = _history.latest()
        assert (_definition.source, _definition.dataset) == ("src", "alpha")
        assert _definition.frequency == str(alpha.frequency)

    def test_given_run_is_reused_and_overwrites_its_own_attempt(self, alpha):
        _run = Run(run_id=_OLD)
        alpha.run(run=_run)
        _record_ = alpha.run(run=_run)
        assert _record_.run_id == _OLD
        assert len(alpha.asset_read().list_files()) == 1

    def test_empty_frame_is_a_run_without_files(self, alpha, monkeypatch):
        monkeypatch.setattr(AlphaDataset, "fetch", lambda self, params=None: pl.DataFrame({"a": []}))
        _record_ = alpha.run()
        assert (_record_.status, _record_.file_count, _record_.row_count) == (RunStatus.SUCCESS, 0, 0)

    def test_params_reach_fetch(self, alpha, monkeypatch):
        _seen = []

        def _fetch(self, params=None):
            _seen.append(params)
            return pl.DataFrame({"a": [1]})

        monkeypatch.setattr(AlphaDataset, "fetch", _fetch)
        alpha.run({"since": "2026"})
        assert _seen == [{"since": "2026"}]

    def test_handler_is_removed_after_the_run(self, alpha):
        _before = list(alpha.log_stream.handlers)
        alpha.run()
        assert alpha.log_stream.handlers == _before


class TestRunWriteMode:
    def test_overwrite_replaces_the_files_of_older_runs(self, alpha):
        alpha.run(run=Run(run_id=_OLD))
        alpha.run(run=Run(run_id=_NEWER))
        _files = alpha.asset_read().list_files()
        assert len(_files) == 1
        assert _NEWER in _files[0]

    def test_append_keeps_the_files_of_older_runs(self, alpha, monkeypatch):
        monkeypatch.setattr(FakeDataset, "write_mode", WriteMode.APPEND)
        alpha.run(run=Run(run_id=_OLD))
        alpha.run(run=Run(run_id=_NEWER))
        assert len(alpha.asset_read().list_files()) == 2


class TestRunFailure:
    def test_failure_is_recorded_and_reraised(self, bound_source):
        _beta = bound_source.dataset("beta")
        with pytest.raises(ValueError, match="partition columns"):
            _beta.run(run=Run(run_id=_OLD))
        _record_ = _record(_beta, _OLD)
        assert _record_.status == RunStatus.FAILED
        assert _record_.error.startswith("ValueError: ")

    def test_failure_writes_no_data(self, bound_source):
        _beta = bound_source.dataset("beta")
        with pytest.raises(ValueError):
            _beta.run()
        assert _beta.asset_read().list_files() == []

    def test_failure_keeps_the_data_of_the_earlier_run(self, alpha, monkeypatch):
        alpha.run(run=Run(run_id=_OLD))

        def _boom(self, params=None):
            raise RuntimeError("provider down")

        monkeypatch.setattr(AlphaDataset, "fetch", _boom)
        with pytest.raises(RuntimeError, match="provider down"):
            alpha.run(run=Run(run_id=_NEWER))
        assert _OLD in alpha.asset_read().list_files()[0]
        assert _record(alpha, _NEWER).error == "RuntimeError: provider down"

    def test_failure_is_the_error_of_the_record_not_an_event(self, alpha, monkeypatch):
        monkeypatch.setattr(AlphaDataset, "fetch", lambda self, params=None: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            alpha.run(run=Run(run_id=_OLD))
        assert alpha.asset_read().read_events(_OLD) == []
        assert _record(alpha, _OLD).status == RunStatus.FAILED

    def test_handler_is_removed_after_a_failure(self, bound_source):
        _beta = bound_source.dataset("beta")
        _before = list(_beta.log_stream.handlers)
        with pytest.raises(ValueError):
            _beta.run()
        assert _beta.log_stream.handlers == _before


class TestRunEventsOfTheRun:
    def test_warnings_during_the_run_become_events(self, alpha, monkeypatch):
        def _transform(self, df):
            self.log_stream.warning("odd value")
            return df

        monkeypatch.setattr(AlphaDataset, "transform", _transform)
        _record_ = alpha.run()
        _events = alpha.asset_read().read_events(_record_.run_id)
        assert [(_e.level, _e.code, _e.message) for _e in _events] == [
            (EventLevel.WARNING, "log_warning", "odd value"),
        ]

    def test_events_of_a_failed_run_are_kept(self, alpha, monkeypatch):
        def _fetch(self, params=None):
            self.log_stream.warning("retrying")
            raise RuntimeError("gave up")

        monkeypatch.setattr(AlphaDataset, "fetch", _fetch)
        with pytest.raises(RuntimeError):
            alpha.run(run=Run(run_id=_OLD))
        _events = alpha.asset_read().read_events(_OLD)
        assert [_e.message for _e in _events] == ["retrying"]

    def test_info_logs_are_not_events(self, alpha):
        _record_ = alpha.run()
        assert alpha.asset_read().read_events(_record_.run_id) == []

    def test_the_run_of_a_redrive_drops_the_events_of_its_earlier_attempt(self, alpha, monkeypatch):
        monkeypatch.setattr(AlphaDataset, "fetch", lambda self, params=None: self.log_stream.warning("w") or 1 / 0)
        with pytest.raises(ZeroDivisionError):
            alpha.run(run=Run(run_id=_OLD))
        monkeypatch.undo()
        alpha.run(run=Run(run_id=_OLD))
        assert alpha.asset_read().read_events(_OLD) == []


class TestFailInterrupted:
    # The current month, where fail_interrupted looks by default
    def _running(self, dataset, owner: str) -> str:
        _run_id: str = Run.new().run_id
        _writer: AssetWrite = dataset.asset_write()
        _writer.start_run(Run(run_id=_run_id), owner, WriteMode.OVERWRITE)
        return _run_id

    def test_a_run_does_not_fail_the_running_records_of_its_owner(self, alpha):
        _run_id = self._running(alpha, "node1")
        alpha.run()
        assert _record(alpha, _run_id).status == RunStatus.RUNNING

    def test_fails_the_running_records_of_its_owner(self, alpha):
        _run_id = self._running(alpha, "node1")
        _failed = alpha.fail_interrupted()
        assert [_r.run_id for _r in _failed] == [_run_id]
        _record_ = _record(alpha, _run_id)
        assert (_record_.status, _record_.error) == (RunStatus.FAILED, "interrupted")

    def test_records_of_other_owners_are_left_alone(self, alpha):
        _run_id = self._running(alpha, "node2")
        assert alpha.fail_interrupted() == []
        assert _record(alpha, _run_id).status == RunStatus.RUNNING

    def test_finished_records_are_left_alone(self, alpha):
        _done = alpha.run()
        assert alpha.fail_interrupted() == []
        assert _record(alpha, _done.run_id).status == RunStatus.SUCCESS

    def test_dataset_without_storage_cannot_do_it(self, log_stream):
        with pytest.raises(RuntimeError, match="BaseSource.dataset"):
            AlphaDataset(log_stream=log_stream).fail_interrupted()


class TestRunClean:
    def test_orphan_health_of_the_written_partition_is_removed(self, alpha):
        _layout = alpha._layout()
        _orphan = _layout.health_location(_layout.data_location({}, _OLD))
        alpha.storage.put(_orphan, b"[]")
        alpha.run()
        assert not alpha.storage.exists(_orphan)

    def test_young_orphan_health_is_left_for_the_run_in_progress(self, alpha):
        _layout = alpha._layout()
        _young = Run.new().run_id
        _orphan = _layout.health_location(_layout.data_location({}, _young))
        alpha.storage.put(_orphan, b"[]")
        alpha.run()
        assert alpha.storage.exists(_orphan)

    def test_failed_clean_does_not_fail_the_run(self, alpha, monkeypatch, log_stream):
        def _boom(self, partitions=None, grace=timedelta(hours=1)):
            raise OSError("disk")

        monkeypatch.setattr(AssetWrite, "clean", _boom)
        _record_ = alpha.run()
        assert _record_.status == RunStatus.SUCCESS
        assert any("clean failed" in _r.getMessage() for _r in log_stream.collector.records)


class TestUnbound:
    def test_dataset_without_storage_cannot_run(self, log_stream):
        _dataset = AlphaDataset(log_stream=log_stream)
        with pytest.raises(RuntimeError, match="BaseSource.dataset"):
            _dataset.run()

    def test_dataset_without_storage_still_fetches_and_transforms(self, log_stream):
        _dataset = AlphaDataset(log_stream=log_stream)
        assert _dataset.transform(_dataset.fetch()).columns == ["a", "b"]
