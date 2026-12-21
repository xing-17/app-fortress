import inspect

import pytest

from app.protocol.run.run import Run
from app.protocol.storage.tests.memory_storage import MemoryStorage
from app.resource.source import SourceFactory
from app.resource.source.akshare.dataset import CITIES, NBS
from app.setting import AkshareSourceSetting

ak = pytest.importorskip("akshare")
pd = pytest.importorskip("pandas")


@pytest.fixture
def source():
    return SourceFactory.load(AkshareSourceSetting(name="akshare"), storage=MemoryStorage())


def test_catalog(source):
    datasets = source.list_datasets()
    assert len(set(source.list_dataset_names())) == len({d.method for d in datasets}) == 73
    for d in datasets:
        assert d.name.startswith("macro_cn_")
        inspect.signature(getattr(ak, d.method)).bind(**NBS.get(d.method, {}))


def test_daily_snapshot(source, monkeypatch):
    from app.internal.util.clock import IClock

    d = source.dataset("macro_cn_industrial_value_added")
    for day, value in [("2026-01-01", 1), ("2026-01-01", 2), ("2026-01-02", 3)]:
        monkeypatch.setattr(IClock, "current_snapshotdate", staticmethod(lambda tz: day))
        monkeypatch.setattr(ak, d.method, lambda: pd.DataFrame({"月份": ["2025年12月份"], "同比增长": [value]}))
        # Overwrite order uses the full run ID, including its random suffix within a second.
        d.run(run=Run(run_id=f"2026010{day[-1]}T00000{value}Z-00000001"))
    monkeypatch.setattr(ak, d.method, pd.DataFrame)
    with pytest.raises(ValueError, match="empty"):
        d.run(run=Run(run_id="20260102T000004Z-00000001"))
    assert sorted(d.asset_read().read()["同比增长"].to_list()) == [2, 3]


def test_regions(source, monkeypatch):
    d = source.dataset("macro_cn_nbs_region")

    def fetch(**params):
        assert params.get("region") is None
        return pd.DataFrame({"2025年第一季度": [1, 2]}, index=["河北省", "山西省"])

    monkeypatch.setattr(ak, d.method, fetch)
    frame = d.fetch()
    assert frame["region"].to_list() == ["河北省", "山西省"]
    assert frame["period"].unique().to_list() == ["2025年第一季度"]


def test_cities(source, monkeypatch):
    d = source.dataset("macro_cn_new_house_price")
    monkeypatch.setattr(ak, d.method, lambda **kw: pd.DataFrame({"城市": list(kw.values())}))
    assert d.fetch()["城市"].n_unique() == len(CITIES) == 70
    monkeypatch.setattr(ak, d.method, lambda **kw: pd.DataFrame({"城市": ["北京"]}))
    with pytest.raises(ValueError, match="Incomplete"):
        d.fetch()


def test_snapshot_metadata(source):
    for dataset in source.list_datasets():
        assert dataset.__class__.__module__.split(".")[-1] == dataset.name
        assert dataset.description.strip()
        assert dataset.partitions == ["snapshotdate"]
        annotations = dataset.list_column_annotations()
        assert [col.name for col in annotations] == [*dataset.origin, "snapshotdate"]
        assert len({col.name for col in annotations}) == len(annotations)
        assert all(col.description.strip() for col in annotations)
