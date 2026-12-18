from __future__ import annotations

import pandas as pd
import polars as pl
import pytest

from app.internal.logstream import LogStream
from app.resource.source.tushare import TushareSource
from app.resource.source.tushare.datasets.tradedates import TradedateDataset
from app.setting._source import TushareSourceSetting


@pytest.fixture
def source(log_stream):
    return TushareSource(name="ts", key="k", log_stream=log_stream)


class TestTushareSource:
    def test_empty_key_is_rejected(self):
        with pytest.raises(ValueError, match="key"):
            TushareSource(name="ts", key="")

    def test_non_positive_ttl_is_rejected(self):
        with pytest.raises(ValueError, match="ttl_hours"):
            TushareSource(name="ts", key="k", ttl_hours=0)

    def test_unknown_dataset_raises(self, source):
        with pytest.raises(ValueError, match="not found"):
            source.dataset("nope")

    def test_dataset_is_bound_to_source_resources(self, source):
        _dataset = source.dataset("tradedates")
        assert isinstance(_dataset, TradedateDataset)
        assert _dataset.log_stream is source.log_stream

    def test_datasets_share_the_source_session(self, source):
        assert source.dataset("tradedates").session is source._session

    def test_key_is_not_in_repr_or_export(self, source):
        assert "'k'" not in repr(source)
        assert "key" not in source.export()

    def test_from_setting_builds_source(self):
        _stream = LogStream(name="given", console_verbose=False)
        _source = TushareSource.from_setting(
            TushareSourceSetting(name="ts", key="k", session_ttl_hours=2), log_stream=_stream
        )
        assert _source.name == "ts"
        assert _source.key == "k"
        assert _source.ttl_hours == 2
        assert _source.log_stream is _stream


class TestTradedatesTransform:
    def test_fetch_and_transform_types_the_columns(self, source, api):
        api.tradecal = pd.DataFrame(
            {
                "exchange": ["SSE", "SSE"],
                "cal_date": ["20240101", "20240102"],
                "is_open": [0, 1],
                "pretrade_date": ["20231229", "20231229"],
            }
        )
        _dataset = source.dataset("tradedates")
        _df = _dataset.transform(_dataset.fetch())
        assert _df.height == 2
        assert _df.schema["cal_date"] == pl.Date
        assert _df.schema["pretrade_date"] == pl.Date
        assert _df.schema["is_open"] == pl.Boolean
        assert _df["is_open"].to_list() == [False, True]
        assert "snapshotdate" in _df.columns

    def test_empty_tushare_result_stays_empty(self, source, api):
        _dataset = source.dataset("tradedates")
        assert _dataset.transform(_dataset.fetch()).is_empty()
