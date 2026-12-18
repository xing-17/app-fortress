from __future__ import annotations

import pytest

from app.internal.logstream import LogStream
from app.resource.source.nswvg import NSWVGSource
from app.resource.source.nswvg.datasets.psi_week import WeekPSIDataset
from app.resource.source.nswvg.datasets.psi_year import YearPSIDataset
from app.setting._source import NSWVGSourceSetting


@pytest.fixture
def source(log_stream, provision_root):
    return NSWVGSource(
        name="nsw",
        provision_path=provision_root,
        log_stream=log_stream,
    )


class TestNSWVGSource:
    def test_discovers_week_and_year_datasets(self, source):
        assert sorted(source.list_dataset_names()) == ["psi_week", "psi_year"]

    def test_unknown_dataset_raises(self, source):
        with pytest.raises(ValueError, match="not found"):
            source.dataset("nope")

    def test_dataset_is_bound_to_source_resources(self, source):
        _dataset = source.dataset("psi_week")
        assert isinstance(_dataset, WeekPSIDataset)
        assert _dataset.provision_path == source.provision_path / "psi_week"
        assert _dataset.log_stream is source.log_stream

    def test_each_dataset_has_its_own_provision_directory(self, source):
        _week = source.dataset("psi_week")
        _year = source.dataset("psi_year")
        assert isinstance(_year, YearPSIDataset)
        assert _week.provision_path != _year.provision_path

    def test_list_datasets_builds_all(self, source):
        assert sorted(_d.name for _d in source.list_datasets()) == ["psi_week", "psi_year"]

    def test_default_provision_path_is_derived_from_name(self, log_stream):
        _source = NSWVGSource(name="nsw", log_stream=log_stream)
        assert _source.provision_path.name == "nsw"

    def test_from_setting_builds_source(self, tmp_path):
        _stream = LogStream(name="given", console_verbose=False)
        _setting = NSWVGSourceSetting(name="nsw", provision_path=str(tmp_path / "prov"))
        _source = NSWVGSource.from_setting(_setting, log_stream=_stream)
        assert _source.name == "nsw"
        assert _source.provision_path == (tmp_path / "prov").resolve()
        assert _source.log_stream is _stream
        assert sorted(_source.list_dataset_names()) == ["psi_week", "psi_year"]
