from __future__ import annotations

import hashlib
import io
from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from app.protocol import (
    COLUMN_RUN_DATETIME,
    COLUMN_RUN_ID,
    AssetLayout,
    AssetRead,
    AssetWrite,
    Kind,
    Run,
    WriteMode,
)
from app.protocol._common.protocol_json import load_rows

R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")
R3 = Run(run_id="20240103T000000Z-00000003")
BASE = "sources/abs/datasets/cpi"


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


@pytest.fixture
def writer(storage, layout):
    return AssetWrite(storage, layout, ["year"])


@pytest.fixture
def reader(storage, layout):
    return AssetRead(storage, layout, ["year"])


def _values(df):
    return sorted(df["value"].to_list()) if df.height else []


def _frame(year, *values):
    return pl.DataFrame({"year": [year] * len(values), "value": list(values)})


def _stored(storage, location):
    return pl.read_parquet(io.BytesIO(storage.get(location)))


class TestAppend:
    def test_one_file_per_partition(self, writer, frame):
        healths = writer.write(frame, R1)
        assert [h.location for h in healths] == [
            f"{BASE}/origin/partitions/year=2023/{R1.run_id}.parquet",
            f"{BASE}/origin/partitions/year=2024/{R1.run_id}.parquet",
        ]
        assert [h.rows for h in healths] == [2, 1]

    def test_partition_columns_are_not_in_the_file(self, writer, storage, frame):
        stored = _stored(storage, writer.write(frame, R1)[0].location)
        assert "year" not in stored.columns
        assert "value" in stored.columns

    def test_health_describes_the_file(self, writer, reader, storage, frame):
        health = writer.write(frame, R1)[0]
        data = storage.get(health.location)
        assert health.bytes == len(data)
        assert health.sha256 == hashlib.sha256(data).hexdigest()
        assert health.run_id == R1.run_id
        assert reader.read_health(health.location) == health

    def test_health_is_stored_as_flat_json_beside_the_data(self, writer, storage, layout, frame):
        health = writer.write(frame, R1)[0]
        location = layout.health_location(health.location)
        assert location == health.location.replace("/partitions/", "/health/").replace(".parquet", ".json")
        rows = load_rows(storage.get(location))
        assert [r["column"] for r in rows] == ["value"]
        assert rows[0]["location"] == health.location

    def test_a_second_run_appends(self, writer, reader):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 2), R2)
        assert _values(reader.read({"year": "2023"})) == [1, 2]

    def test_rows_are_not_deduplicated(self, writer, reader):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 1), R2)
        assert _values(reader.read()) == [1, 1]

    def test_empty_df_writes_nothing(self, writer, storage):
        assert writer.write(_frame("2023"), R1) == []
        assert storage.list_objects("") == []

    def test_df_without_columns_writes_nothing(self, writer, storage):
        assert writer.write(pl.DataFrame(), R1) == []
        assert storage.list_objects("") == []

    def test_unpartitioned_dataset(self, storage, layout):
        writer = AssetWrite(storage, layout)
        health = writer.write(pl.DataFrame({"value": [1, 2]}), R1)[0]
        assert health.location == f"{BASE}/origin/partitions/{R1.run_id}.parquet"
        assert _values(AssetRead(storage, layout).read()) == [1, 2]

    def test_two_partition_keys(self, storage, layout):
        writer = AssetWrite(storage, layout, ["year", "month"])
        df = pl.DataFrame({"year": ["2024", "2024"], "month": ["01", "02"], "value": [1, 2]})
        healths = writer.write(df, R1)
        assert [h.location for h in healths] == [
            f"{BASE}/origin/partitions/year=2024/month=01/{R1.run_id}.parquet",
            f"{BASE}/origin/partitions/year=2024/month=02/{R1.run_id}.parquet",
        ]

    def test_non_string_partition_values_become_location_strings(self, storage, layout):
        writer = AssetWrite(storage, layout, ["day", "n"])
        df = pl.DataFrame({"day": [date(2024, 1, 2)], "n": [7], "value": [1]})
        assert writer.write(df, R1)[0].location.endswith(f"day=2024-01-02/n=7/{R1.run_id}.parquet")

    def test_mode_may_be_given_as_a_string(self, writer, reader):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 2), R2, mode="overwrite")
        assert _values(reader.read()) == [2]


class TestReservedColumns:
    def test_both_are_stamped_on_every_file(self, writer, storage, frame):
        for health in writer.write(frame, R1):
            stored = _stored(storage, health.location)
            assert stored[COLUMN_RUN_DATETIME].to_list() == [datetime(2024, 1, 1, tzinfo=timezone.utc)] * stored.height
            assert stored[COLUMN_RUN_ID].to_list() == [R1.run_id] * stored.height
            assert stored.schema[COLUMN_RUN_DATETIME] == pl.Datetime("us", "UTC")
            assert stored.schema[COLUMN_RUN_ID] == pl.String

    def test_the_old_columns_are_gone(self, writer, storage, frame):
        stored = _stored(storage, writer.write(frame, R1)[0].location)
        assert stored.columns == ["value", COLUMN_RUN_DATETIME, COLUMN_RUN_ID]

    def test_unpartitioned_and_overwrite_files_are_stamped_too(self, storage, layout):
        writer = AssetWrite(storage, layout)
        writer.write(pl.DataFrame({"value": [1]}), R1)
        health = writer.write(pl.DataFrame({"value": [2]}), R2, mode=WriteMode.OVERWRITE)[0]
        stored = _stored(storage, health.location)
        assert stored[COLUMN_RUN_ID].to_list() == [R2.run_id]

    def test_the_file_name_is_the_run_id_of_the_rows(self, writer, storage, frame):
        health = writer.write(frame, R2)[0]
        stem = health.location.rsplit("/", 1)[1].removesuffix(".parquet")
        assert _stored(storage, health.location)[COLUMN_RUN_ID].unique().to_list() == [stem] == [R2.run_id]

    def test_health_leaves_them_out(self, writer, frame):
        health = writer.write(frame, R1)[0]
        assert [c.name for c in health.columns] == ["value"]


class TestValidation:
    def test_missing_partition_column(self, writer, storage):
        with pytest.raises(ValueError, match="partition"):
            writer.write(pl.DataFrame({"value": [1]}), R1)
        assert storage.list_objects("") == []

    def test_reserved_column(self, writer, storage):
        df = pl.DataFrame({"year": ["2023"], "_frts_run_id": ["x"]})
        with pytest.raises(ValueError, match="reserved"):
            writer.write(df, R1)
        assert storage.list_objects("") == []

    @pytest.mark.parametrize("name", ["_frts_run_date", "_frts_run_time", "_frts_other", "_frts_run_datetime"])
    def test_any_reserved_prefix_is_rejected(self, writer, name):
        with pytest.raises(ValueError, match="reserved"):
            writer.write(pl.DataFrame({"year": ["2023"], "value": [1], name: [1]}), R1)

    def test_a_df_without_a_data_column_is_rejected(self, writer, storage):
        with pytest.raises(ValueError, match="data column"):
            writer.write(pl.DataFrame({"year": ["2023"]}), R1)
        assert storage.list_objects("") == []

    def test_null_partition_value_writes_nothing(self, writer, storage):
        df = pl.DataFrame({"year": ["2023", None], "value": [1, 2]})
        with pytest.raises(ValueError, match="null"):
            writer.write(df, R1)
        assert storage.list_objects("") == []

    def test_unsafe_partition_value_writes_nothing(self, writer, storage):
        df = pl.DataFrame({"year": ["2023", "../x"], "value": [1, 2]})
        with pytest.raises(ValueError):
            writer.write(df, R1)
        assert storage.list_objects("") == []

    def test_unknown_mode(self, writer):
        with pytest.raises(ValueError):
            writer.write(_frame("2023", 1), R1, mode="upsert")


class TestOverwrite:
    def test_overwrite_deletes_older_files_and_their_health(self, writer, reader, storage, layout):
        first = writer.write(_frame("2023", 1, 2), R1)[0]
        second = writer.write(_frame("2023", 9), R2, mode=WriteMode.OVERWRITE)[0]
        assert not storage.exists(first.location)
        assert not storage.exists(layout.health_location(first.location))
        assert storage.exists(layout.health_location(second.location))
        assert _values(reader.read()) == [9]

    def test_overwrite_touches_only_its_own_partition(self, writer, reader):
        writer.write(pl.DataFrame({"year": ["2023", "2024"], "value": [1, 2]}), R1)
        writer.write(_frame("2023", 9), R2, mode=WriteMode.OVERWRITE)
        assert _values(reader.read({"year": "2024"})) == [2]
        assert _values(reader.read({"year": "2023"})) == [9]

    def test_overwrite_of_every_older_file_in_the_partition(self, writer, reader):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 2), R2)
        writer.write(_frame("2023", 9), R3, mode=WriteMode.OVERWRITE)
        assert _values(reader.read()) == [9]

    def test_overwrite_of_an_empty_partition_just_writes(self, writer, reader):
        writer.write(_frame("2023", 1), R1, mode=WriteMode.OVERWRITE)
        assert _values(reader.read()) == [1]

    def test_append_after_overwrite_keeps_both(self, writer, reader):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 2), R2, mode=WriteMode.OVERWRITE)
        writer.write(_frame("2023", 3), R3)
        assert _values(reader.read()) == [2, 3]

    def test_overwrite_of_an_overwrite(self, writer, reader):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 2), R2, mode=WriteMode.OVERWRITE)
        writer.write(_frame("2023", 3), R3, mode=WriteMode.OVERWRITE)
        assert _values(reader.read()) == [3]

    def test_an_older_overwrite_never_deletes_a_newer_file(self, writer, reader):
        writer.write(_frame("2023", 3), R3)
        writer.write(_frame("2023", 2), R2, mode=WriteMode.OVERWRITE)
        assert _values(reader.read()) == [2, 3]

    def test_overwrite_never_deletes_its_own_file(self, writer, reader):
        writer.write(_frame("2023", 2), R2, mode=WriteMode.OVERWRITE)
        writer.write(_frame("2023", 2), R2, mode=WriteMode.OVERWRITE)
        assert _values(reader.read()) == [2]

    def test_only_the_files_directly_in_the_partition_folder_are_looked_at(self, storage, layout):
        writer = AssetWrite(storage, layout, ["year", "month"])
        writer.write(pl.DataFrame({"year": ["2023"], "month": ["01"], "value": [1]}), R1)
        writer.write(pl.DataFrame({"year": ["2023"], "month": ["02"], "value": [2]}), R2, mode=WriteMode.OVERWRITE)
        assert _values(AssetRead(storage, layout, ["year", "month"]).read()) == [1, 2]

    def test_an_unpartitioned_overwrite_replaces_the_whole_dataset(self, storage, layout):
        writer = AssetWrite(storage, layout)
        writer.write(pl.DataFrame({"value": [1]}), R1)
        writer.write(pl.DataFrame({"value": [2]}), R2, mode=WriteMode.OVERWRITE)
        assert _values(AssetRead(storage, layout).read()) == [2]


class TestRetry:
    def test_same_run_overwrites_its_own_file(self, writer, reader, storage):
        first = writer.write(_frame("2023", 1, 2), R1)[0]
        again = writer.write(_frame("2023", 99), R1)[0]
        assert again.location == first.location
        assert _values(reader.read()) == [99]
        assert reader.read_health(first.location) == again

    def test_same_data_is_idempotent(self, writer, reader, storage):
        first = writer.write(_frame("2023", 1, 2), R1)
        before = {o.location: o.bytes for o in storage.list_objects("")}
        second = writer.write(_frame("2023", 1, 2), R1)
        assert first == second
        assert {o.location: o.bytes for o in storage.list_objects("")} == before
        assert _values(reader.read()) == [1, 2]

    def test_a_retry_of_an_overwrite_finishes_the_deletion(self, writer, reader, storage):
        old = writer.write(_frame("2023", 1), R1)[0]
        new = writer.write(_frame("2023", 9), R2, mode=WriteMode.OVERWRITE)[0]
        # Put back what a crashed deletion left
        storage.put(old.location, b"stale")
        writer.write(_frame("2023", 9), R2, mode=WriteMode.OVERWRITE)
        assert not storage.exists(old.location)
        assert reader.list_files() == [new.location]


class TestClean:
    def _orphan(self, writer, storage, layout):
        health = writer.write(_frame("2023", 1), R1)[0]
        storage.delete(health.location)
        return layout.health_location(health.location)

    def test_a_health_without_data_is_deleted(self, writer, storage, layout):
        orphan = self._orphan(writer, storage, layout)
        assert storage.exists(orphan)
        assert writer.clean() is None
        assert not storage.exists(orphan)

    def test_a_health_with_data_is_kept(self, writer, storage, layout):
        health = writer.write(_frame("2023", 1), R1)[0]
        writer.clean()
        assert storage.exists(layout.health_location(health.location))

    def test_only_the_given_partitions_are_cleaned(self, writer, storage, layout):
        a = writer.write(_frame("2023", 1), R1)[0]
        b = writer.write(_frame("2024", 1), R1)[0]
        storage.delete(a.location)
        storage.delete(b.location)
        writer.clean([{"year": "2023"}])
        assert not storage.exists(layout.health_location(a.location))
        assert storage.exists(layout.health_location(b.location))

    def test_no_partitions_cleans_nothing(self, writer, storage, layout):
        orphan = self._orphan(writer, storage, layout)
        writer.clean([])
        assert storage.exists(orphan)

    def test_a_dataset_without_files_is_fine(self, writer):
        writer.clean()
        writer.clean([{"year": "2023"}])

    def test_an_orphan_inside_the_grace_period_is_kept(self, writer, storage, layout):
        recent = Run.new()
        health = writer.write(_frame("2023", 1), recent)[0]
        storage.delete(health.location)
        orphan = layout.health_location(health.location)
        writer.clean()
        assert storage.exists(orphan)

    def test_an_orphan_older_than_the_grace_period_is_deleted(self, writer, storage, layout):
        old = Run.new(datetime.now(timezone.utc) - timedelta(hours=1, minutes=1))
        health = writer.write(_frame("2023", 1), old)[0]
        storage.delete(health.location)
        writer.clean()
        assert not storage.exists(layout.health_location(health.location))

    def test_the_grace_period_can_be_given(self, writer, storage, layout):
        recent = Run.new()
        health = writer.write(_frame("2023", 1), recent)[0]
        storage.delete(health.location)
        writer.clean(grace=timedelta(0))
        assert not storage.exists(layout.health_location(health.location))
        health = writer.write(_frame("2024", 1), recent)[0]
        storage.delete(health.location)
        writer.clean(grace=timedelta(days=1))
        assert storage.exists(layout.health_location(health.location))

    def test_data_is_never_touched(self, writer, reader, storage, layout):
        writer.write(_frame("2023", 1), R1)
        writer.write(_frame("2023", 2), R2)
        storage.delete(layout.health_location(reader.list_files()[0]))
        writer.clean()
        assert _values(reader.read()) == [1, 2]


class TestRead:
    def test_reads_need_no_health(self, writer, reader, storage, layout):
        health = writer.write(_frame("2023", 1), R1)[0]
        storage.delete(layout.health_location(health.location))
        assert _values(reader.read()) == [1]

    def test_an_orphan_health_is_not_data(self, writer, reader, storage, layout):
        health = writer.write(_frame("2023", 1), R1)[0]
        orphan = layout.data_location({"year": "2023"}, R2.run_id)
        storage.put(layout.health_location(orphan), storage.get(layout.health_location(health.location)))
        assert reader.list_files() == [health.location]

    def test_kind_of_the_health_folder(self, writer, storage, layout):
        writer.write(_frame("2023", 1), R1)
        assert len(storage.list_objects(layout.kind_path(Kind.HEALTH))) == 1
