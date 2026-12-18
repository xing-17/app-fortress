from __future__ import annotations

import pytest

from app.internal.constant.frequencyoption import FrequencyOption
from app.resource.source._common._dataset import BaseDataset
from app.resource.source._common.tests.fakes.ok.alpha import AlphaDataset


@pytest.fixture
def dataset(source):
    return source.dataset("alpha")


class TestDatasetIdentity:
    def test_class_defaults(self):
        assert AlphaDataset.partitions == []
        assert AlphaDataset.description == ""
        assert AlphaDataset.column_annotations == []
        assert AlphaDataset.frequency == FrequencyOption.DAY

    def test_undeclared_column_desc_is_empty(self, dataset):
        _spec = dataset.get_column_annotation("anything")
        assert (_spec.description, _spec.unit) == ("", "")

    def test_declared_column_desc_is_returned(self, source):
        _spec = source.dataset("beta").get_column_annotation("a")
        assert (_spec.description, _spec.unit) == ("First column", "kg")

    def test_list_column_descs_is_a_copy(self, source):
        _dataset = source.dataset("beta")
        _descs = _dataset.list_column_annotations()
        _descs.clear()
        assert len(_dataset.list_column_annotations()) == 2

    def test_dataset_shares_the_source_log_stream(self, dataset, source):
        assert dataset.log_stream is source.log_stream

    def test_log_stream_is_required(self):
        with pytest.raises(TypeError):
            AlphaDataset()

    def test_base_dataset_is_abstract(self):
        assert BaseDataset.__abstractmethods__ == {"fetch", "transform"}


class TestDatasetEtl:
    def test_fetch_then_transform(self, dataset):
        _df = dataset.transform(dataset.fetch())
        assert _df.columns == ["a", "b"]
        assert _df["b"].to_list() == [2, 4, 6]


class TestDatasetExport:
    def test_export_contains_identity_fields(self, dataset):
        _res = dataset.export()
        assert _res["provider"] == "tushare"
        assert _res["name"] == "alpha"
        assert _res["frequency"] == "DAY"
        assert _res["partitions"] == []
        assert "log_stream" not in _res
