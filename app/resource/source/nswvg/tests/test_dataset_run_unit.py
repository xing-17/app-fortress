from __future__ import annotations

import pytest

from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.constant.constant import EventLevel, WriteMode
from app.protocol.run.run import Run
from app.protocol.run.run_status import RunStatus
from app.resource.source._common._factory import SourceFactory
from app.resource.source.nswvg.datasets.psi_week import WeekPSIDataset
from app.resource.source.nswvg.datasets.psi_year import YearPSIDataset
from app.resource.source.nswvg.tests.conftest import dat, make_item, modern_b
from app.resource.vault import build_storage
from app.setting import LocalVaultSetting, NSWVGSourceSetting

_FIRST = "20250101T000000Z-aaaaaaaa"


@pytest.fixture
def week(log_stream, provision_root, tmp_path):
    _vault = LocalVaultSetting(name="v", path=str(tmp_path / "vault"))
    _source = SourceFactory.load(
        NSWVGSourceSetting(name="nsw", provision_path=str(provision_root)),
        log_stream=log_stream,
        storage=build_storage(_vault),
        owner="node1",
    )
    return _source.dataset("psi_week")


def _add_week(dataset, key: str, **kwargs) -> None:
    make_item(dataset.provision_path, key, {"a.DAT": dat(modern_b(**kwargs))})


def _partitions(dataset) -> list[dict[str, str]]:
    _locations = dataset.asset_read().list_files()
    return sorted((AssetLayoutParse.parse(_l).partitions for _l in _locations), key=lambda _p: _p["date"])


class TestWriteMode:
    def test_nswvg_datasets_overwrite(self):
        assert WeekPSIDataset.write_mode == WriteMode.OVERWRITE
        assert YearPSIDataset.write_mode == WriteMode.OVERWRITE


class TestRunDelta:
    def test_default_run_writes_every_item_as_a_partition(self, week):
        _add_week(week, "20260105")
        _add_week(week, "20260112")
        _record = week.run()
        assert _record.status == RunStatus.SUCCESS
        assert (_record.file_count, _record.row_count) == (2, 2)
        assert _partitions(week) == [{"date": "2026-01-05"}, {"date": "2026-01-12"}]

    def test_data_is_transformed_and_keeps_the_partition_value(self, week):
        _add_week(week, "20260105", price="500000")
        week.run()
        _df = week.asset_read().read()
        assert _df["purchase_price"].to_list() == [500000.0]
        assert _df["date"].to_list() == ["2026-01-05"]

    def test_second_run_without_new_items_writes_nothing(self, week):
        _add_week(week, "20260105")
        week.run()
        _record = week.run()
        assert (_record.status, _record.file_count) == (RunStatus.SUCCESS, 0)
        assert len(week.asset_read().list_files()) == 1

    def test_second_run_writes_only_the_new_items(self, week):
        _add_week(week, "20260105")
        week.run()
        _add_week(week, "20260112")
        _record = week.run()
        assert _record.file_count == 1
        assert _partitions(week) == [{"date": "2026-01-05"}, {"date": "2026-01-12"}]

    def test_run_without_provision_items_is_an_empty_success(self, week):
        _record = week.run()
        assert (_record.status, _record.file_count) == (RunStatus.SUCCESS, 0)


class TestRunFull:
    def test_full_run_replaces_the_partitions_written_before(self, week):
        _add_week(week, "20260105", price="100")
        week.run(run=Run(run_id=_FIRST))
        _add_week(week, "20260105", price="200")
        _record = week.run({"mode": "full"})
        assert _record.file_count == 1
        assert len(week.asset_read().list_files()) == 1
        assert week.asset_read().read()["purchase_price"].to_list() == [200.0]

    def test_unknown_mode_fails_the_run(self, week):
        with pytest.raises(ValueError, match="Unknown run mode"):
            week.run({"mode": "incremental"}, run=Run(run_id=_FIRST))
        assert week.asset_read().read_run(_FIRST).status == RunStatus.FAILED


class TestRunItemFailure:
    @pytest.fixture
    def failing(self, week, monkeypatch):
        _add_week(week, "20260105")
        _add_week(week, "20260112")
        _fetch = WeekPSIDataset.fetch

        def _bad_second(self, params=None):
            if (params or {}).get("key") == "20260112":
                raise RuntimeError("unreadable")
            return _fetch(self, params)

        monkeypatch.setattr(WeekPSIDataset, "fetch", _bad_second)
        return week

    def test_run_fails_after_trying_every_item(self, failing):
        with pytest.raises(RuntimeError, match=r"1 of 2 items failed: \['20260112'\]"):
            failing.run(run=Run(run_id=_FIRST))
        _record = failing.asset_read().read_run(_FIRST)
        assert _record.status == RunStatus.FAILED
        assert "20260112" in _record.error

    def test_items_that_worked_keep_their_data(self, failing):
        with pytest.raises(RuntimeError):
            failing.run()
        assert _partitions(failing) == [{"date": "2026-01-05"}]

    def test_failed_item_is_an_error_event_of_its_partition(self, failing):
        with pytest.raises(RuntimeError):
            failing.run(run=Run(run_id=_FIRST))
        _events = failing.asset_read().read_events(_FIRST)
        assert [(_e.level, _e.code, _e.partition) for _e in _events] == [
            (EventLevel.ERROR, "item_failed", "date=2026-01-12"),
        ]

    def test_next_delta_run_picks_up_the_failed_item(self, failing, monkeypatch):
        with pytest.raises(RuntimeError):
            failing.run()
        monkeypatch.undo()
        _record = failing.run()
        assert _record.file_count == 1
        assert _partitions(failing) == [{"date": "2026-01-05"}, {"date": "2026-01-12"}]
