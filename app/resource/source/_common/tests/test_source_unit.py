from __future__ import annotations

from pathlib import Path

import pytest

from app.internal.logstream import LogStream
from app.resource.source._common._source import BaseSource
from app.resource.source._common.tests.fakes.base import FakeAbstractSource, FakeSource
from app.resource.source._common.tests.fakes.ok.alpha import AlphaDataset
from app.resource.source._common.tests.fakes.ok.beta import BetaDataset


class TestSourceInit:
    def test_keeps_the_given_log_stream(self, source, log_stream):
        assert source.log_stream is log_stream

    def test_log_stream_defaults_to_stream_named_after_source(self):
        _source = FakeSource(name="my_src")
        assert isinstance(_source.log_stream, LogStream)
        assert _source.log_stream.name == "my_src"

    def test_description_defaults_to_none(self, source):
        assert source.description is None

    def test_max_threads_below_one_raises(self):
        with pytest.raises(ValueError, match="max_threads"):
            FakeSource(name="src", max_threads=0)

    def test_provision_path_defaults_under_the_base_path_by_name(self):
        _source = FakeSource(name="src")
        assert _source.provision_path == (FakeSource._provision_base_path / "src").resolve()

    def test_explicit_provision_path_is_resolved(self, tmp_path):
        _source = FakeSource(name="src", provision_path=str(tmp_path / "p"))
        assert _source.provision_path == Path(tmp_path / "p").resolve()

    def test_name_is_required(self):
        with pytest.raises(TypeError):
            FakeSource()

    def test_storage_defaults_to_none(self, source):
        assert source.storage is None

    def test_owner_defaults_to_the_source_name(self, source):
        assert source.owner == "src"

    def test_explicit_owner_is_kept(self, bound_source):
        assert bound_source.owner == "node1"

    def test_base_source_is_abstract(self):
        assert BaseSource.__abstractmethods__ == {"from_setting"}


class TestDatasetDiscovery:
    def test_list_dataset_classes_finds_only_classes_defined_in_modules(self):
        _classes = FakeSource.list_dataset_classes()
        assert sorted(c.name for c in _classes) == ["alpha", "beta"]

    def test_imported_base_classes_are_not_discovered(self):
        _classes = FakeSource.list_dataset_classes()
        assert all(c.__module__.endswith((".alpha", ".beta")) for c in _classes)

    def test_abstract_dataset_class_raises_type_error(self):
        with pytest.raises(TypeError, match="is abstract"):
            FakeAbstractSource(name="src")

    def test_list_dataset_names(self, source):
        assert sorted(source.list_dataset_names()) == ["alpha", "beta"]

    def test_get_dataset_class_by_name(self, source):
        assert source.get_dataset_class("alpha") is AlphaDataset
        assert source.get_dataset_class("beta") is BetaDataset

    def test_get_dataset_class_unknown_returns_none(self, source):
        assert source.get_dataset_class("nope") is None


class TestSourceDataset:
    def test_dataset_builds_instance_of_named_class(self, source):
        assert isinstance(source.dataset("alpha"), AlphaDataset)

    def test_dataset_unknown_name_raises(self, source):
        with pytest.raises(ValueError, match="not found"):
            source.dataset("nope")

    def test_dataset_is_bound_to_storage_source_and_owner(self, bound_source, storage):
        _dataset = bound_source.dataset("alpha")
        assert (_dataset.storage, _dataset.source, _dataset.owner) == (storage, "src", "node1")

    def test_dataset_is_built_once_per_name(self, source):
        assert source.dataset("alpha") is source.dataset("alpha")
        assert source.dataset("alpha") is not source.dataset("beta")

    def test_dataset_receives_the_provider_kwargs(self, source, monkeypatch):
        monkeypatch.setattr(FakeSource, "_dataset_kwargs", lambda self, klass: {"extra": klass.name}, raising=True)
        with pytest.raises(TypeError, match="extra"):
            source.dataset("alpha")


class TestListDatasets:
    def test_returns_one_dataset_per_class(self, source):
        _datasets = source.list_datasets()
        assert sorted(d.name for d in _datasets) == ["alpha", "beta"]

    def test_instances_are_cached_between_calls(self, source):
        _first = source.list_datasets()
        _second = source.list_datasets()
        assert all(a is b for a, b in zip(_first, _second))

    def test_returned_list_is_a_copy(self, source):
        _first = source.list_datasets()
        _first.clear()
        assert len(source.list_datasets()) == 2


class TestShowAndExport:
    def test_show_logs_source_and_every_dataset(self, source, log_stream):
        source.show()
        _messages = [r.getMessage() for r in log_stream.collector.records]
        assert any("src" in m for m in _messages)
        assert any("alpha" in m for m in _messages)
        assert any("beta" in m for m in _messages)

    def test_export_contains_identity(self, source):
        _res = source.export()
        assert _res["provider"] == "tushare"
        assert _res["type"] == "org"
        assert _res["board"] == str(source.board)
        assert _res["country"] == str(source.country)
        assert _res["name"] == "src"
        assert _res["provision_path"] == str(source.provision_path)
        assert "log_stream" not in _res
