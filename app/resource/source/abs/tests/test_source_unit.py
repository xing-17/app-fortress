from __future__ import annotations

import pytest

from app.internal.constant.frequencyoption import FrequencyOption
from app.internal.logstream import LogStream
from app.resource.source.abs import ABSSource
from app.resource.source.abs.datasets.job_vacancies_quarter import JobVacanciesQuarterDataset
from app.setting._source import ABSSourceSetting


@pytest.fixture
def source(log_stream):
    return ABSSource(name="abs", log_stream=log_stream)


class TestABSSource:
    def test_non_positive_timeout_is_rejected(self):
        with pytest.raises(ValueError, match="timeout_seconds"):
            ABSSource(name="abs", timeout_seconds=0)

    def test_unknown_dataset_raises(self, source):
        with pytest.raises(ValueError, match="not found"):
            source.dataset("nope")

    def test_dataset_is_bound_to_source_resources(self, source):
        _dataset = source.dataset("job_vacancies_quarter")
        assert isinstance(_dataset, JobVacanciesQuarterDataset)
        assert _dataset.log_stream is source.log_stream
        assert _dataset.timeout_seconds == source.timeout_seconds

    def test_datasets_share_the_source_client(self, source):
        assert source.dataset("job_vacancies_quarter").client is source._client

    def test_dataset_metadata(self):
        assert JobVacanciesQuarterDataset.dataflow_id == "JV"
        assert JobVacanciesQuarterDataset.frequency == FrequencyOption.QUARTER

    def test_export_does_not_include_client(self, source):
        assert "client" not in source.dataset("job_vacancies_quarter").export()

    def test_from_setting_builds_source(self):
        _stream = LogStream(name="given", console_verbose=False)
        _source = ABSSource.from_setting(ABSSourceSetting(name="abs", timeout_seconds=30), log_stream=_stream)
        assert _source.name == "abs"
        assert _source.timeout_seconds == 30
        assert _source.log_stream is _stream
        assert "job_vacancies_quarter" in _source.list_dataset_names()
