from __future__ import annotations

import pytest

from app.internal.logstream import LogStream
from app.resource.source.rba import RBADataset, RBASource
from app.resource.source.rba.datasets import G4CPIMonthDataset
from app.setting._source import RBASourceSetting


class TestRBASource:
    def test_unknown_dataset_raises(self, source):
        with pytest.raises(ValueError, match="not found"):
            source.dataset("nope")

    def test_dataset_is_bound_to_source_resources(self, source):
        _dataset = source.dataset("g4_cpi_month")
        assert isinstance(_dataset, G4CPIMonthDataset)
        assert _dataset.log_stream is source.log_stream

    def test_from_setting_builds_source(self):
        _stream = LogStream(name="given", console_verbose=False)
        _source = RBASource.from_setting(RBASourceSetting(name="rba"), log_stream=_stream)
        assert _source.name == "rba"
        assert _source.log_stream is _stream
        assert "g4_cpi_month" in _source.list_dataset_names()


class TestRBADatasets:
    def test_every_dataset_declares_a_table_no(self, source):
        for _name in source.list_dataset_names():
            _klass = source.get_dataset_class(_name)
            assert issubclass(_klass, RBADataset)
            assert _klass.table_no
