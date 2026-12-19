from __future__ import annotations

import pytest

from app.internal.constant.sourceprovider import SourceProvider
from app.internal.logstream import LogStream
from app.resource.source._common._factory import SourceFactory
from app.resource.source._common._source import BaseSource
from app.resource.source.abs.source import ABSSource
from app.resource.source.rba.source import RBASource
from app.resource.source.tushare.source import TushareSource
from app.resource._client.local.client import LocalObjectClient
from app.resource.vault.object_storage import ObjectStorage
from app.setting._source import (
    ABSSourceSetting,
    NSWVGSourceSetting,
    RBASourceSetting,
    TushareSourceSetting,
)


class TestSourceFactoryGet:
    def test_get_tushare_returns_tushare_source_class(self):
        assert SourceFactory.get(SourceProvider.TUSHARE) is TushareSource

    def test_get_accepts_plain_string_provider(self):
        assert SourceFactory.get("tushare") is TushareSource

    def test_get_returned_class_is_subclass_of_base_source(self):
        assert issubclass(SourceFactory.get(SourceProvider.TUSHARE), BaseSource)

    def test_get_unknown_provider_raises_value_error(self):
        with pytest.raises(ValueError, match="No source registered"):
            SourceFactory.get("not_a_provider")

    def test_get_abs_and_rba_return_their_source_classes(self):
        assert SourceFactory.get(SourceProvider.ABS) is ABSSource
        assert SourceFactory.get(SourceProvider.RBA) is RBASource

    def test_get_unregistered_provider_raises_value_error(self, monkeypatch):
        monkeypatch.delitem(SourceFactory._registry, SourceProvider.ABS)
        with pytest.raises(ValueError, match="No source registered"):
            SourceFactory.get(SourceProvider.ABS)


class TestSourceFactoryRegistryValidation:
    def test_get_raises_type_error_when_target_is_not_a_class(self, monkeypatch):
        monkeypatch.setitem(SourceFactory._registry, "not_a_class", "os:getcwd")
        with pytest.raises(TypeError, match="Expecting class"):
            SourceFactory.get("not_a_class")

    def test_get_raises_type_error_when_target_is_not_base_source_subclass(self, monkeypatch):
        monkeypatch.setitem(
            SourceFactory._registry,
            "not_base_source",
            "app.resource.source._common._factory:SourceFactory",
        )
        with pytest.raises(TypeError, match="Expecting subclass of BaseSource"):
            SourceFactory.get("not_base_source")

    def test_registered_targets_all_resolve_to_base_source_subclasses(self):
        for _provider in SourceFactory._registry:
            assert issubclass(SourceFactory.get(_provider), BaseSource)


class TestSourceFactoryLoad:
    def test_load_returns_tushare_source_instance(self):
        setting = TushareSourceSetting(
            name="prod_tushare",
            key="token",
            session_ttl_hours=2,
        )
        source = SourceFactory.load(setting)
        assert isinstance(source, TushareSource)
        assert source.name == "prod_tushare"
        assert source.key == "token"
        assert source.ttl_hours == 2

    def test_load_abs_returns_abs_source_instance(self):
        source = SourceFactory.load(ABSSourceSetting(name="abs"))
        assert isinstance(source, ABSSource)

    def test_load_passes_the_log_stream(self):
        _stream = LogStream(name="given", console_verbose=False)
        source = SourceFactory.load(ABSSourceSetting(name="abs"), log_stream=_stream)
        assert source.log_stream is _stream

    @pytest.mark.parametrize(
        "setting",
        [
            ABSSourceSetting(name="abs"),
            RBASourceSetting(name="rba"),
            NSWVGSourceSetting(name="nsw"),
            TushareSourceSetting(name="ts", key="token"),
        ],
    )
    def test_load_passes_storage_and_owner_to_every_provider(self, setting, tmp_path):
        _storage = ObjectStorage(LocalObjectClient(tmp_path))
        source = SourceFactory.load(setting, storage=_storage, owner="node1")
        assert (source.storage, source.owner) == (_storage, "node1")
        _dataset = source.list_datasets()[0]
        assert (_dataset.storage, _dataset.source, _dataset.owner) == (_storage, setting.name, "node1")
