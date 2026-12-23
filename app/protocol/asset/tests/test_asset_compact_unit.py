from __future__ import annotations

import random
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
from app.protocol._common.protocol_json import dump_rows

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
        compactor.compact(run=C2, full=True)
        assert _sorted(compacted.read()).equals(first)
        assert compacted.read_snapshot()[0].run_id == C2.run_id

    def test_the_replaced_files_are_deleted_at_once(self, writer, storage, layout, compacted):
        _fill(writer)
        previous = Run.new(datetime.now(timezone.utc) - timedelta(minutes=10))
        latest = Run.new()
        AssetCompact(storage, layout).compact(run=previous)
        AssetCompact(storage, layout).compact(run=latest, full=True)
        for kind in ("partitions", "health"):
            names = [o.location for o in storage.list_objects(f"{BASE}/compact/{kind}")]
            assert names and all(latest.run_id in n for n in names)
        assert all(latest.run_id in f for f in compacted.list_files())

    def test_leftovers_older_than_the_grace_period_are_deleted(self, writer, storage, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        storage.delete(f"{BASE}/compact/snapshot.json")
        compactor.compact(run=C2, grace=NOW)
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


class TestIncremental:
    def _paths(self, storage):
        prefix = f"{BASE}/origin/partitions/"
        return {o.location[len(prefix) :] for o in storage.list_objects(prefix)}

    def test_the_sources_of_the_files_are_the_origin_files(self, writer, storage, layout):
        _fill(writer)
        files = AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        assert all(len(f.sources) == 1 for f in files)
        assert {s for f in files for s in f.sources} == self._paths(storage)

    def test_nothing_changed_writes_nothing(self, writer, storage, layout, compacted):
        _fill(writer)
        first = AssetCompact(storage, layout).compact(run=C1)
        before = [(o.location, o.bytes) for o in storage.list_objects(f"{BASE}/compact")]
        assert AssetCompact(storage, layout).compact(run=C2) == first
        assert [(o.location, o.bytes) for o in storage.list_objects(f"{BASE}/compact")] == before
        assert compacted.read_snapshot() == first

    def test_a_new_origin_file_only_adds_a_file(self, writer, storage, layout, origin, compacted):
        _fill(writer)
        first = AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        writer.write(_df(("2025", "01", 99)), Run(run_id="20240104T000000Z-00000004"))
        files = AssetCompact(storage, layout, target_bytes=1).compact(run=C2)
        assert files[: len(first)] == first
        assert len(files) == len(first) + 1
        assert files[-1].run_id == C2.run_id
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    def test_an_overwrite_only_makes_the_files_that_lost_a_source_again(
        self, writer, storage, layout, origin, compacted
    ):
        _fill(writer)
        first = AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        writer.write(_df(("2024", "01", 5)), Run(run_id="20240105T000000Z-00000005"), WriteMode.OVERWRITE)
        files = AssetCompact(storage, layout, target_bytes=1).compact(run=C2)

        # Two files held 2024/01, they are gone and one new file holds the overwrite
        assert len(files) == len(first) - 2 + 1
        assert [f for f in files if f.run_id == C1.run_id] == [
            f for f in first if not any("month=01" in s for s in f.sources)
        ]
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))
        names = {o.location for o in storage.list_objects(f"{BASE}/compact/partitions")}
        assert names == {f.location for f in files}

    def test_the_unfinished_last_file_is_made_again_with_the_new_data(self, writer, storage, layout, origin, compacted):
        _fill(writer)
        (first,) = AssetCompact(storage, layout).compact(run=C1)
        writer.write(_df(("2025", "01", 99)), Run(run_id="20240104T000000Z-00000004"))
        (second,) = AssetCompact(storage, layout).compact(run=C2)
        assert second.run_id == C2.run_id
        assert set(first.sources) < set(second.sources)
        assert not storage.exists(first.location)
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    def test_a_snapshot_without_sources_is_packed_again(self, writer, storage, layout, origin, compacted):
        _fill(writer)
        AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        legacy = [{**f.to_row(), "sources": ""} for f in compacted.read_snapshot()]
        storage.put(f"{BASE}/compact/snapshot.json", dump_rows(legacy))
        files = AssetCompact(storage, layout, target_bytes=1).compact(run=C2)
        assert all(f.run_id == C2.run_id and f.sources for f in files)
        assert _sorted(compacted.read()).equals(_sorted(origin.read()))

    def test_full_packs_everything_again(self, writer, storage, layout, compacted):
        _fill(writer)
        AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        files = AssetCompact(storage, layout, target_bytes=1).compact(run=C2, full=True)
        assert len(files) == 6
        assert all(f.run_id == C2.run_id for f in files)
        assert compacted.read_snapshot() == files

    def test_a_snapshot_that_changed_meanwhile_is_not_replaced(self, writer, storage, layout, compacted):
        _fill(writer)
        compactor = AssetCompact(storage, layout, target_bytes=1)
        compactor.compact(run=C1)
        writer.write(_df(("2025", "01", 99)), Run(run_id="20240104T000000Z-00000004"))

        class _Switch(AssetCompact):
            # Another run commits after this one has read the snapshot it starts from
            def _write_group(self, run, seq, locations):
                AssetCompact(storage, layout, target_bytes=1).compact(run=Run(run_id="20240203T000000Z-000000c3"))
                return super()._write_group(run, seq, locations)

        assert _Switch(storage, layout, target_bytes=1).compact(run=C2) == []
        assert {f.run_id for f in compacted.read_snapshot()} >= {"20240203T000000Z-000000c3"}
        names = [o.location for o in storage.list_objects(f"{BASE}/compact")]
        assert not any(C2.run_id in n for n in names)


class TestConcurrent:
    def test_an_older_run_does_not_replace_a_newer_snapshot(self, writer, storage, compacted, compactor):
        _fill(writer)
        compactor.compact(run=C2)
        assert compactor.compact(run=C1, grace=NOW, full=True) == []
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
        AssetCompact(counter, layout, target_bytes=1).compact(run=C2, grace=NOW, full=True)
        total = counter.ops
        assert total > 5

        for crash_at in range(total):
            self._setup(storage, layout)
            crashing = CrashingStorage(storage, crash_at=crash_at)
            with pytest.raises(Crash):
                AssetCompact(crashing, layout, target_bytes=1).compact(run=C2, grace=NOW, full=True)

            assert _sorted(origin.read()).equals(expected)
            assert _sorted(compacted.read()).equals(expected)

            # Repeating the run finishes the job and leaves a clean tier
            AssetCompact(storage, layout, target_bytes=1).compact(run=C2, grace=NOW, full=True)
            assert _sorted(compacted.read()).equals(expected)
            names = [o.location for o in storage.list_objects(f"{BASE}/compact")]
            assert all(C2.run_id in n or n.endswith("snapshot.json") for n in names)

    def test_a_vanished_origin_file_fails_the_run_and_removes_its_files(self, writer, storage, layout, compacted):
        _fill(writer)
        AssetCompact(storage, layout, target_bytes=1).compact(run=C1)
        before = compacted.read_snapshot()

        flaky = CrashingStorage(storage, vanish=R3.run_id)
        with pytest.raises(FileNotFoundError):
            AssetCompact(flaky, layout, target_bytes=1).compact(run=C2, full=True)

        assert compacted.read_snapshot() == before
        names = [o.location for o in storage.list_objects(f"{BASE}/compact")]
        assert not any(C2.run_id in n for n in names)

    def test_kinds_of_the_compact_tier_are_partitions_and_health(self, writer, storage, compactor):
        _fill(writer)
        compactor.compact(run=C1)
        folders = {o.location.split("/")[5] for o in storage.list_objects(f"{BASE}/compact")}
        assert folders == {Kind.PARTITIONS.value, Kind.HEALTH.value, "snapshot.json"}


def _rows(df):
    return sorted(df.select(sorted(df.columns)).rows(), key=repr)


def _at(year, step):
    return Run.new(datetime(year, 3, 1, tzinfo=timezone.utc) + timedelta(seconds=step))


class TestNoLoss:
    # Random appends, overwrites and compacts, some of them cut short by a crash.
    # Right after a compact finishes the compact tier must hold exactly the rows of origin,
    # a crash must leave the tier either as it was or as it would have been.
    @pytest.mark.parametrize("seed", range(60))
    def test_the_compact_tier_never_loses_or_doubles_a_row(
        self, storage, layout, compact_layout, writer, origin, compacted, seed
    ):
        rng = random.Random(seed)
        counter = 0
        for step in range(40):
            action = rng.choice(["append", "append", "overwrite", "compact", "compact", "full", "crash"])
            if action in ("append", "overwrite"):
                rows = []
                for _ in range(rng.randint(1, 3)):
                    part = (rng.choice(["2023", "2024"]), rng.choice(["01", "02", "03"]))
                    for _ in range(rng.randint(1, 4)):
                        counter += 1
                        rows.append((*part, counter))
                mode = WriteMode.OVERWRITE if action == "overwrite" else WriteMode.APPEND
                writer.write(_df(*rows), _at(2024, step), mode)
                continue
            if not _origin_objects(storage):
                continue

            target = rng.choice([1, 300, 1500, 10**9])
            expected = _rows(origin.read())
            if action == "crash":
                before = _rows(compacted.read())
                crashing = CrashingStorage(storage, crash_at=rng.randint(0, 15))
                try:
                    AssetCompact(crashing, layout, target_bytes=target).compact(run=_at(2025, step), grace=NOW)
                except Crash:
                    pass
                assert _rows(compacted.read()) in (before, expected)

            AssetCompact(storage, layout, target_bytes=target).compact(
                run=_at(2026, step),
                grace=NOW,
                full=action == "full",
            )
            assert _rows(compacted.read()) == expected

            # Every origin file is in exactly one compact file and every compact file is complete
            snapshot = compacted.read_snapshot()
            prefix = f"{BASE}/origin/partitions/"
            paths = sorted(o.location[len(prefix) :] for o in _origin_objects(storage) if o.location.startswith(prefix))
            assert sorted(s for f in snapshot for s in f.sources) == paths
            assert sum(f.rows for f in snapshot) == len(expected)
            for f in snapshot:
                assert storage.exists(f.location)
                assert storage.exists(compact_layout.health_location(f.location))

    def test_a_crash_at_any_point_of_an_incremental_run_loses_nothing(self, storage, layout, writer, origin, compacted):
        for step, part in enumerate([("2023", "01"), ("2023", "02"), ("2024", "01"), ("2024", "02")]):
            writer.write(_df((*part, step)), _at(2024, step))
        AssetCompact(storage, layout, target_bytes=1).compact(run=_at(2025, 0))
        before = _rows(compacted.read())
        saved = {o.location: storage.get(o.location) for o in storage.list_objects(f"{BASE}/compact")}

        # A new file, and an overwrite that deletes one: the run has to add, to remake and to delete
        writer.write(_df(("2025", "01", 100)), _at(2024, 10))
        writer.write(_df(("2024", "01", 101)), _at(2024, 11), WriteMode.OVERWRITE)
        expected = _rows(origin.read())
        assert expected != before

        def _restore():
            for o in storage.list_objects(f"{BASE}/compact"):
                storage.delete(o.location)
            for location, data in saved.items():
                storage.put(location, data)

        counting = CrashingStorage(storage)
        AssetCompact(counting, layout, target_bytes=1).compact(run=_at(2026, 0), grace=NOW)
        assert _rows(compacted.read()) == expected
        total = counting.ops
        assert total > 4

        for crash_at in range(total):
            _restore()
            assert _rows(compacted.read()) == before

            crashing = CrashingStorage(storage, crash_at=crash_at)
            with pytest.raises(Crash):
                AssetCompact(crashing, layout, target_bytes=1).compact(run=_at(2026, 1), grace=NOW)
            assert _rows(origin.read()) == expected
            assert _rows(compacted.read()) in (before, expected)

            # Repeating the run finishes the job
            AssetCompact(storage, layout, target_bytes=1).compact(run=_at(2026, 2), grace=NOW)
            assert _rows(compacted.read()) == expected
