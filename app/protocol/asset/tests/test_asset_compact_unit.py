from __future__ import annotations

from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from app.protocol import (
    AssetCompact,
    AssetLayout,
    AssetRead,
    AssetWrite,
    Kind,
    Run,
    Tier,
    WriteMode,
)

R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")
R3 = Run(run_id="20240103T000000Z-00000003")
C1 = Run(run_id="20240201T000000Z-000000c1")
C2 = Run(run_id="20240202T000000Z-000000c2")

BASE = "sources/abs/datasets/cpi"
NOW = timedelta(0)


class Crash(RuntimeError):
    pass


class CrashingStorage:
    # Raises before the Nth mutation, the way a process dies between two operations
    def __init__(self, inner, crash_at=None, vanish=None):
        self.inner = inner
        self.crash_at = crash_at
        self.vanish = vanish
        self.ops = 0

    def _tick(self):
        if self.crash_at is not None and self.ops == self.crash_at:
            raise Crash(f"crash before operation {self.ops}")
        self.ops += 1

    def put(self, location, data):
        self._tick()
        self.inner.put(location, data)

    def delete(self, location):
        self._tick()
        self.inner.delete(location)

    def get(self, location):
        if self.vanish is not None and self.vanish in location:
            raise FileNotFoundError(location)
        return self.inner.get(location)

    def list_objects(self, path):
        return self.inner.list_objects(path)

    def exists(self, location):
        return self.inner.exists(location)


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


@pytest.fixture
def compact_layout():
    return AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT)


@pytest.fixture
def writer(storage, layout):
    return AssetWrite(storage, layout, ["year", "month"])


@pytest.fixture
def origin(storage, layout):
    return AssetRead(storage, layout, ["year", "month"])


@pytest.fixture
def compacted(storage, compact_layout):
    return AssetRead(storage, compact_layout)


@pytest.fixture
def compactor(storage, layout):
    return AssetCompact(storage, layout)


def _df(*rows):
    return pl.DataFrame(
        {"year": [r[0] for r in rows], "month": [r[1] for r in rows], "value": [r[2] for r in rows]},
    )


def _sorted(df):
    return df.sort(df.columns)


def _fill(writer):
    writer.write(_df(("2023", "12", 1), ("2024", "01", 2), ("2024", "02", 3)), R1)
    writer.write(_df(("2024", "01", 20), ("2024", "03", 4)), R2)
    writer.write(_df(("2024", "02", 30)), R3)


def _origin_objects(storage):
    return storage.list_objects(f"{BASE}/origin")


class TestCompact:
    def test_the_compact_tier_reads_like_origin(self, writer, origin, compacted, compactor):
        _fill(writer)
        files = compactor.compact(run=C1)
        assert len(files) == 1
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    def test_partition_columns_are_real_string_columns_in_front(self, writer, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        df = compacted.read()
        assert df.columns[:2] == ["year", "month"]
        assert df.schema["year"] == pl.String
        assert {"_frts_run_id", "_frts_run_datetime"} <= set(df.columns)

    def test_rows_are_ordered_by_partition_then_run(self, writer, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        df = compacted.read()
        keys = list(zip(df["year"].to_list(), df["month"].to_list(), df["_frts_run_id"].to_list()))
        assert keys == sorted(keys)

    def test_a_file_has_no_partition_folder_and_a_health(self, writer, compacted, compactor, storage):
        _fill(writer)
        (file,) = compactor.compact(run=C1)
        assert file.location == f"{BASE}/compact/partitions/{C1.run_id}-00000.parquet"
        assert (file.run_id, file.partition, file.rows) == (C1.run_id, "", 6)
        assert storage.exists(f"{BASE}/compact/health/{C1.run_id}-00000.json")
        assert storage.exists(f"{BASE}/compact/snapshot.json")

    def test_the_health_covers_the_business_columns_only(self, writer, compacted, compactor):
        _fill(writer)
        (file,) = compactor.compact(run=C1)
        health = compacted.read_health(file.location)
        assert (health.location, health.run_id, health.rows, health.bytes) == (file.location, C1.run_id, 6, file.bytes)
        assert [c.name for c in health.columns] == ["value"]
        assert health.duplicate_rows == 0

    def test_the_snapshot_lists_the_files(self, writer, compacted, compactor):
        _fill(writer)
        files = compactor.compact(run=C1)
        assert compacted.read_snapshot() == files
        assert compacted.list_files() == [f.location for f in files]

    def test_a_filter_on_the_compact_tier_is_applied_to_the_rows(self, writer, origin, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        for partition in ({"year": "2024"}, {"year": "2024", "month": "01"}, {"month": "02"}):
            assert _sorted(compacted.read(partition)).equals(_sorted(origin.read(partition)))
        assert compacted.read({"year": "2030"}).is_empty()
        assert compacted.read({"nope": "1"}).is_empty()

    def test_origin_is_not_changed(self, writer, storage, compactor):
        _fill(writer)
        before = [(o.location, storage.get(o.location)) for o in _origin_objects(storage)]
        compactor.compact(run=C1)
        assert [(o.location, storage.get(o.location)) for o in _origin_objects(storage)] == before

    def test_a_dataset_without_partitions(self, storage, layout):
        AssetWrite(storage, layout, []).write(pl.DataFrame({"value": [1, 2]}), R1)
        AssetWrite(storage, layout, []).write(pl.DataFrame({"value": [3]}), R2)
        AssetCompact(storage, layout).compact(run=C1)
        df = AssetRead(storage, AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT)).read()
        assert sorted(df["value"].to_list()) == [1, 2, 3]

    def test_a_file_of_a_failed_run_is_compacted_like_any_other(self, writer, origin, compacted, compactor):
        writer.start_run(R1, "node", WriteMode.APPEND)
        writer.write(_df(("2024", "01", 1)), R1)
        writer.fail_run(R1, "boom")
        compactor.compact(run=C1)
        assert compacted.read()["value"].to_list() == [1]

    def test_overwrite_is_not_looked_at(self, writer, origin, compacted, compactor):
        writer.write(_df(("2024", "01", 1)), R1, WriteMode.APPEND)
        writer.write(_df(("2024", "01", 2)), R2, WriteMode.APPEND)
        compactor.compact(run=C1)
        assert sorted(compacted.read()["value"].to_list()) == [1, 2]

    def test_files_with_different_columns_are_combined(self, storage, layout):
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2023"], "a": [1]}), R1)
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2024"], "b": [2]}), R2)
        AssetCompact(storage, layout).compact(run=C1)
        reader = AssetRead(storage, AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT))
        df = reader.read()
        assert set(df.columns) >= {"year", "a", "b"}
        assert df.height == 2

    def test_an_empty_origin_writes_nothing(self, storage, compactor):
        assert compactor.compact(run=C1) == []
        assert storage.list_objects(f"{BASE}/compact") == []


class TestGroups:
    def test_a_group_is_closed_when_it_reaches_the_target(self, writer, storage, layout, origin, compacted):
        _fill(writer)
        files = AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        assert len(files) == 6  # one origin file per partition and run
        assert [f.location.rsplit("-", 1)[1] for f in files] == [f"{i:05d}.parquet" for i in range(6)]
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    def test_the_groups_cover_consecutive_partition_ranges(self, writer, storage, layout, compacted):
        _fill(writer)
        AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        seen = []
        for location in compacted.list_files():
            df = compacted.read_file(location)
            seen.append((df["year"][0], df["month"][0]))
        assert seen == sorted(seen)

    def test_a_target_between_one_and_all(self, writer, storage, layout, origin, compacted):
        _fill(writer)
        sizes = [o.bytes for o in storage.list_objects(f"{BASE}/origin/partitions")]
        files = AssetCompact(storage, layout, target_bytes=sum(sizes) // 2).compact(run=C1)
        assert 1 < len(files) < len(sizes)
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    @pytest.mark.parametrize("target", [0, -1])
    def test_the_target_must_be_positive(self, storage, layout, target):
        with pytest.raises(ValueError):
            AssetCompact(storage, layout, target_bytes=target)

    def test_the_layout_must_be_origin(self, storage, compact_layout):
        with pytest.raises(ValueError):
            AssetCompact(storage, compact_layout)


class TestRepeat:
    def test_compacting_twice_reads_the_same(self, writer, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        first = _sorted(compacted.read())
        compactor.compact(run=C2)
        assert _sorted(compacted.read()).equals(first)
        assert compacted.read_snapshot()[0].run_id == C2.run_id

    def test_the_previous_files_stay_for_the_grace_period(self, writer, storage, layout, compacted):
        _fill(writer)
        previous = Run.new(datetime.now(timezone.utc) - timedelta(minutes=10))
        latest = Run.new()
        AssetCompact(storage, layout).compact(run=previous)
        AssetCompact(storage, layout).compact(run=latest)
        names = [o.location for o in storage.list_objects(f"{BASE}/compact/partitions")]
        assert any(previous.run_id in n for n in names)
        assert any(latest.run_id in n for n in names)
        assert all(latest.run_id in f for f in compacted.list_files())

    def test_files_older_than_the_grace_period_are_deleted(self, writer, storage, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        compactor.compact(run=C2)
        for kind in ("partitions", "health"):
            names = [o.location for o in storage.list_objects(f"{BASE}/compact/{kind}")]
            assert names and all(C2.run_id in n for n in names)

    def test_new_origin_data_shows_after_the_next_compact(self, writer, origin, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        writer.write(_df(("2025", "01", 99)), Run(run_id="20240104T000000Z-00000004"))
        assert 99 not in compacted.read()["value"].to_list()
        compactor.compact(run=C2)
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    def test_overwritten_origin_files_leave_the_compact_tier(self, writer, origin, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        writer.write(_df(("2024", "01", 5)), Run(run_id="20240105T000000Z-00000005"), WriteMode.OVERWRITE)
        compactor.compact(run=C2)
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))
        assert 2 not in compacted.read()["value"].to_list()


class TestConcurrent:
    def test_an_older_run_does_not_replace_a_newer_snapshot(self, writer, storage, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C2)
        assert compactor.compact(run=C1, grace=NOW) == []
        assert compacted.read_snapshot()[0].run_id == C2.run_id
        names = [o.location for o in storage.list_objects(f"{BASE}/compact")]
        assert not any(C1.run_id in n for n in names)

    def test_the_files_of_a_run_in_progress_are_not_deleted_by_a_newer_one(self, writer, storage, layout, compactor):
        _fill(writer)
        running = Run.new(datetime.now(timezone.utc) - timedelta(minutes=5))
        latest = Run.new()
        # The older run has written its files but not its snapshot yet
        compactor.compact(run=running)
        storage.delete(f"{BASE}/compact/snapshot.json")
        AssetCompact(storage, layout).compact(run=latest)
        names = [o.location for o in storage.list_objects(f"{BASE}/compact/partitions")]
        assert any(running.run_id in n for n in names)


class TestCrash:
    def _setup(self, storage, layout):
        # A fresh compact tier holding the snapshot of C1
        for o in storage.list_objects(f"{BASE}/compact"):
            storage.delete(o.location)
        _fill(AssetWrite(storage, layout, ["year", "month"]))
        AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        return AssetRead(storage, AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT))

    def test_a_crash_at_any_point_loses_nothing(self, storage, layout):
        compacted = self._setup(storage, layout)
        origin = AssetRead(storage, layout, ["year", "month"])
        expected = _sorted(origin.read())

        # Count the mutations of a clean run first
        counter = CrashingStorage(storage)
        AssetCompact(counter, layout, target_bytes=1).compact(run=C2, grace=NOW)
        total = counter.ops
        assert total > 5

        for crash_at in range(total):
            self._setup(storage, layout)
            crashing = CrashingStorage(storage, crash_at=crash_at)
            with pytest.raises(Crash):
                AssetCompact(crashing, layout, target_bytes=1).compact(run=C2, grace=NOW)

            assert _sorted(origin.read()).equals(expected)
            assert _sorted(compacted.read()).equals(expected)

            # Repeating the run finishes the job and leaves a clean tier
            AssetCompact(storage, layout, target_bytes=1).compact(run=C2, grace=NOW)
            assert _sorted(compacted.read()).equals(expected)
            names = [o.location for o in storage.list_objects(f"{BASE}/compact")]
            assert all(C2.run_id in n or n.endswith("snapshot.json") for n in names)

    def test_a_vanished_origin_file_fails_the_run_and_removes_its_files(self, writer, storage, layout, compacted):
        _fill(writer)
        AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        before = compacted.read_snapshot()

        flaky = CrashingStorage(storage, vanish=R3.run_id)
        with pytest.raises(FileNotFoundError):
            AssetCompact(flaky, layout, target_bytes=1).compact(run=C2)

        assert compacted.read_snapshot() == before
        names = [o.location for o in storage.list_objects(f"{BASE}/compact")]
        assert not any(C2.run_id in n for n in names)

    def test_kinds_of_the_compact_tier_are_partitions_and_health(self, writer, storage, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        folders = {o.location.split("/")[5] for o in storage.list_objects(f"{BASE}/compact")}
        assert folders == {Kind.PARTITIONS.value, Kind.HEALTH.value, "snapshot.json"}
