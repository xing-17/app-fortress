from __future__ import annotations

import pytest

from app.internal.constant.sourceprovider import SourceProvider
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.constant.constant import WriteMode
from app.resource.source._common._factory import SourceFactory

_PROVIDERS = [SourceProvider.ABS, SourceProvider.RBA, SourceProvider.NSWVG, SourceProvider.TUSHARE]


def _dataset_classes():
    _res = []
    for _provider in _PROVIDERS:
        for _klass in SourceFactory.get(_provider).list_dataset_classes():
            _res.append(pytest.param(_klass, id=f"{_provider}-{_klass.name}"))
    return _res


class TestEveryDataset:
    @pytest.mark.parametrize("klass", _dataset_classes())
    def test_write_mode_is_declared(self, klass):
        assert klass.write_mode in WriteMode

    @pytest.mark.parametrize("klass", _dataset_classes())
    def test_name_and_partitions_fit_the_layout(self, klass):
        _layout = AssetLayout(source="src", dataset=klass.name)
        _layout.partition_path({_key: "x" for _key in klass.partitions})
