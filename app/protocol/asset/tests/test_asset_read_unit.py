from __future__ import annotations

import io

import polars as pl
import pytest

from app.protocol import AssetLayout, AssetRead, AssetWrite, ObjectInfo, Run, Tier

R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


@pytest.fixture
def writer(storage, layout):
    return AssetWrite(storage, layout, ["year", "month"])


@pytest.fixture
def reader(storage, layout):
    return AssetRead(storage, layout, ["year", "month"])


def _df(*rows):
    return pl.DataFrame(
        {"year": [r[0] for r in rows], "month": [r[1] for r in rows], "value": [r[2] for r in rows]},
    )


class _SpyStorage:
    def __init__(self, inner):
        self.inner = inner
        self.paths: list[str] = []
        self.gets: list[str] = []

    def list_objects(self, path):
        self.paths.append(path)
        return self.inner.list_objects(path)

    def get(self, location):
        self.gets.append(location)
        return self.inner.get(location)

    def __getattr__(self, name):
        return getattr(self.inner, name)


class TestRead:
    def test_partition_columns_are_added_back_as_strings(self, writer, reader):
        writer.write(_df(("2024", "01", 1)), R1)
        df = reader.read()
        assert df.columns[:3] == ["year", "month", "value"]
        assert df["year"].to_list() == ["2024"]
        assert df.schema["month"] == pl.String
        assert df["month"].to_list() == ["01"]

    def test_empty_lake_reads_an_empty_frame(self, reader):
        assert reader.read().is_empty()
        assert reader.list_files() == []

    def test_filter_on_a_subset_of_keys(self, writer, reader):
        writer.write(_df(("2024", "01", 1), ("2024", "02", 2), ("2025", "01", 3)), R1)
        assert sorted(reader.read({"year": "2024"})["value"].to_list()) == [1, 2]
        assert reader.read({"month": "01"})["value"].sort().to_list() == [1, 3]
        assert reader.read({"year": "2025", "month": "01"})["value"].to_list() == [3]
        assert reader.read({"year": "2030"}).is_empty()

    def test_filter_value_may_be_given_as_a_number(self, storage, layout):
        writer = AssetWrite(storage, layout, ["year"])
        writer.write(pl.DataFrame({"year": [2024], "value": [1]}), R1)
        assert AssetRead(storage, layout, ["year"]).read({"year": 2024})["value"].to_list() == [1]

    def test_leading_keys_list_only_their_folder(self, writer, layout, storage):
        writer.write(_df(("2024", "01", 1), ("2025", "01", 3)), R1)
        spy = _SpyStorage(storage)
        AssetRead(spy, layout, ["year", "month"]).read({"year": "2024"})
        assert spy.paths == ["sources/abs/datasets/cpi/origin/partitions/year=2024"]

    def test_a_filter_that_skips_a_leading_key_lists_everything(self, writer, layout, storage):
        writer.write(_df(("2024", "01", 1)), R1)
        spy = _SpyStorage(storage)
        AssetRead(spy, layout, ["year", "month"]).read({"month": "01"})
        assert spy.paths == ["sources/abs/datasets/cpi/origin/partitions"]

    def test_a_reader_without_declared_keys_lists_everything(self, writer, layout, storage):
        writer.write(_df(("2024", "01", 1)), R1)
        spy = _SpyStorage(storage)
        AssetRead(spy, layout).read({"year": "2024"})
        assert spy.paths == ["sources/abs/datasets/cpi/origin/partitions"]

    def test_one_listing_and_only_the_data_files_are_read(self, writer, layout, storage):
        writer.write(_df(("2024", "01", 1), ("2025", "01", 3)), R1)
        spy = _SpyStorage(storage)
        AssetRead(spy, layout, ["year", "month"]).read()
        assert len(spy.paths) == 1
        assert all(g.endswith(".parquet") for g in spy.gets)

    def test_files_with_different_columns_are_combined(self, storage, layout):
        writer = AssetWrite(storage, layout, ["year"])
        writer.write(pl.DataFrame({"year": ["2023"], "a": [1]}), R1)
        writer.write(pl.DataFrame({"year": ["2024"], "b": [2]}), R2)
        df = AssetRead(storage, layout, ["year"]).read()
        assert set(df.columns) >= {"year", "a", "b"}
        assert df.height == 2

    def test_run_columns_survive_the_read(self, writer, reader):
        writer.write(_df(("2024", "01", 1)), R1)
        df = reader.read()
        assert df["_frts_run_id"].to_list() == [R1.run_id]
        assert "_frts_run_datetime" in df.columns

    def test_a_file_without_reserved_columns_is_still_read(self, reader, storage, layout):
        location = layout.data_location({"year": "2024", "month": "01"}, R1.run_id)
        buffer = io.BytesIO()
        pl.DataFrame({"value": [1]}).write_parquet(buffer)
        storage.put(location, buffer.getvalue())
        assert reader.list_files() == [location]
        assert reader.read()["value"].to_list() == [1]

    def test_a_file_of_a_failed_run_is_read_like_any_other(self, writer, reader):
        writer.start_run(R1, "node", "append")
        writer.write(_df(("2024", "01", 1)), R1)
        writer.fail_run(R1, "boom")
        assert reader.read()["value"].to_list() == [1]

    def test_a_compact_layout_has_no_snapshot_in_origin(self, reader):
        with pytest.raises(ValueError):
            reader.read_snapshot()

    def test_a_compact_tier_without_a_snapshot_reads_nothing(self, storage):
        compact = AssetRead(storage, AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT))
        assert compact.read_snapshot() == []
        assert compact.list_files() == []
        assert compact.read().is_empty()

    def test_listing_ignores_other_datasets(self, storage, layout):
        AssetWrite(storage, AssetLayout(source="abs", dataset="other"), []).write(pl.DataFrame({"value": [5]}), R1)
        AssetWrite(storage, layout, []).write(pl.DataFrame({"value": [1]}), R1)
        assert AssetRead(storage, layout).read()["value"].to_list() == [1]

    def test_effective_files_rule_is_gone(self):
        assert not hasattr(AssetRead, "effective")

    def test_listed_objects_are_object_infos(self, storage):
        storage.put("a.bin", b"1")
        assert storage.list_objects("") == [ObjectInfo(location="a.bin", bytes=1)]
