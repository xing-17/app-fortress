from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import polars as pl
import pytest

from app.protocol import (
    AssetDefinitionHistory,
    AssetLayout,
    AssetRead,
    AssetWrite,
    Kind,
    LocalStorage,
    Run,
    RunStatus,
    WriteMode,
)

R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")
R3 = Run(run_id="20240103T000000Z-00000003")
YEARS = ["2022", "2023", "2024"]
MONTHS = ["2024-01"]


class Crash(RuntimeError):
    pass


class CrashingStorage:
    # Raises before the Nth mutation, the way a process dies between two operations
    def __init__(self, inner, crash_at=None):
        self.inner = inner
        self.crash_at = crash_at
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

    def list_objects(self, path):
        return self.inner.list_objects(path)

    def get(self, location):
        return self.inner.get(location)

    def exists(self, location):
        return self.inner.exists(location)


def _df(years, base):
    return pl.DataFrame({"year": years, "value": [base + i for i in range(len(years))]})


def _by_year(df):
    result: dict[str, list[int]] = {}
    if df.is_empty():
        return result
    for year, value in zip(df["year"].to_list(), df["value"].to_list()):
        result.setdefault(year, []).append(value)
    return {k: sorted(v) for k, v in result.items()}


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


def _writer(storage, layout):
    return AssetWrite(storage, layout, ["year"])


def _reader(storage, layout):
    return AssetRead(storage, layout, ["year"])


def _flow(storage, layout, run, df, mode):
    writer = _writer(storage, layout)
    writer.start_run(run, "node", mode)
    healths = writer.write(df, run, mode)
    writer.finish_run(run, healths)


def _assert_meta_resolves(store, layout):
    # Every file has a health, and the health names a definition version that exists
    reader = _reader(store, layout)
    versions = {h8 for _, h8 in AssetDefinitionHistory(store, layout).versions()}
    for location in reader.list_files():
        health = reader.read_health(location)
        assert health is not None
        assert health.location == location
        assert health.definition_hash[:8] in versions


def _operations(tmp_path, layout, scenario, seed=None):
    # How many mutations the scenario makes when nothing fails
    store = LocalStorage(tmp_path / "count")
    if seed:
        seed(store, layout)
    counter = CrashingStorage(store)
    scenario(counter, layout)
    return counter.ops


def _append_scenario(storage, layout):
    _flow(storage, layout, R1, _df(YEARS, 10), WriteMode.APPEND)


def _overwrite_scenario(storage, layout):
    _flow(storage, layout, R2, _df(YEARS, 100), WriteMode.OVERWRITE)


class TestCrashDuringAppend:
    def test_every_crash_point(self, tmp_path, layout):
        total = _operations(tmp_path, layout, _append_scenario)
        # start_run: record and two deletes; write: the definition, then health and data for each of three
        # partitions; finish_run: files and record
        assert total == 3 + 1 + 6 + 2
        for point in range(total):
            root = tmp_path / f"append-{point}"
            with pytest.raises(Crash):
                _append_scenario(CrashingStorage(LocalStorage(root), point), layout)

            store = LocalStorage(root)
            reader = _reader(store, layout)
            seen = _by_year(reader.read())
            # A partition is either fully there or not there, never half
            assert all(seen[y] == [10 + YEARS.index(y)] for y in seen)

            # The record is still running, and a restart fails it
            record = reader.read_run(R1.run_id)
            if record is not None:
                assert record.status is RunStatus.RUNNING
            _writer(store, layout).fail_interrupted("node", MONTHS)
            if record is not None:
                assert reader.read_run(R1.run_id).status is RunStatus.FAILED

            # Starting the same run again converges to the final state
            _append_scenario(store, layout)
            assert _by_year(reader.read()) == {y: [10 + i] for i, y in enumerate(YEARS)}
            record = reader.read_run(R1.run_id)
            assert (record.status, record.error, record.file_count, record.row_count) == (RunStatus.SUCCESS, "", 3, 3)
            assert len(reader.read_files(R1.run_id)) == 3
            _assert_meta_resolves(store, layout)


class TestCrashDuringOverwrite:
    @staticmethod
    def _seed(store, layout):
        _flow(store, layout, R1, _df(YEARS, 10), WriteMode.APPEND)

    def test_every_crash_point(self, tmp_path, layout):
        total = _operations(tmp_path, layout, _overwrite_scenario, self._seed)
        # start_run: record and two deletes; write: no new definition, then health, data and two deletions for
        # each of three partitions; finish_run: files and record
        assert total == 3 + 12 + 2

        old = {y: [10 + i] for i, y in enumerate(YEARS)}
        new = {y: [100 + i] for i, y in enumerate(YEARS)}
        for point in range(total + 1):
            root = tmp_path / f"overwrite-{point}"
            store = LocalStorage(root)
            self._seed(store, layout)

            try:
                _overwrite_scenario(CrashingStorage(store, point), layout)
            except Crash:
                pass

            reader = _reader(store, layout)
            seen = _by_year(reader.read())
            # Every year keeps its data: the old, the new, or both while the deletion is pending, never neither
            assert set(seen) == set(YEARS)
            for year in YEARS:
                assert seen[year] in (old[year], new[year], sorted(old[year] + new[year]))

            _overwrite_scenario(store, layout)
            assert _by_year(reader.read()) == new
            # The deleted files are gone for good
            assert [o for o in reader.list_files() if R1.run_id in o] == []
            _writer(store, layout).clean()
            _assert_meta_resolves(store, layout)
            health_dir = layout.kind_path(Kind.HEALTH)
            assert len(store.list_objects(health_dir)) == len(reader.list_files())

    def test_a_crash_after_the_data_commits_leaves_both_until_the_next_run(self, tmp_path, layout):
        store = LocalStorage(tmp_path / "lake")
        _writer(store, layout).write(_df(["2023"], 1), R1)
        # health, data, then the crash before the deletion of the old file
        with pytest.raises(Crash):
            _writer(CrashingStorage(store, 2), layout).write(_df(["2023"], 9), R2, mode=WriteMode.OVERWRITE)
        assert _by_year(_reader(store, layout).read()) == {"2023": [1, 9]}
        _writer(store, layout).write(_df(["2023"], 9), R2, mode=WriteMode.OVERWRITE)
        assert _by_year(_reader(store, layout).read()) == {"2023": [9]}

    def test_a_crash_before_the_data_commits_keeps_the_old_data(self, tmp_path, layout):
        store = LocalStorage(tmp_path / "lake")
        _writer(store, layout).write(_df(["2023"], 1), R1)
        # the definition does not change, the crash comes before the health of the overwrite
        with pytest.raises(Crash):
            _writer(CrashingStorage(store, 0), layout).write(_df(["2023"], 9), R2, mode=WriteMode.OVERWRITE)
        assert _by_year(_reader(store, layout).read()) == {"2023": [1]}


class TestConcurrentWrites:
    def test_partitions_written_at_once_do_not_interfere(self, tmp_path, layout):
        store = LocalStorage(tmp_path / "lake")
        years = [str(2000 + i) for i in range(16)]

        def write(year):
            return _writer(store, layout).write(_df([year] * 3, int(year) * 10), R1)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(write, years))

        assert all(len(r) == 1 for r in results)
        seen = _by_year(_reader(store, layout).read())
        assert seen == {y: [int(y) * 10, int(y) * 10 + 1, int(y) * 10 + 2] for y in years}

    def test_the_same_run_retried_in_parallel_writes_one_copy(self, tmp_path, layout):
        store = LocalStorage(tmp_path / "lake")

        def write(_):
            return _writer(store, layout).write(_df(["2023"], 1), R1)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(write, range(8)))

        assert _by_year(_reader(store, layout).read()) == {"2023": [1]}
        assert len(AssetDefinitionHistory(store, layout).versions()) == 1

    def test_overwrites_of_different_partitions(self, tmp_path, layout):
        store = LocalStorage(tmp_path / "lake")
        _writer(store, layout).write(_df(YEARS, 10), R1)

        def overwrite(year):
            return _writer(store, layout).write(_df([year], 500), R2, mode=WriteMode.OVERWRITE)

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(overwrite, YEARS))

        assert _by_year(_reader(store, layout).read()) == {y: [500] for y in YEARS}

    def test_concurrent_overwrites_of_one_partition_never_empty_it(self, tmp_path, layout):
        store = LocalStorage(tmp_path / "lake")
        _writer(store, layout).write(_df(["2023"], 1), R1)

        def overwrite(item):
            run, base = item
            return _writer(store, layout).write(_df(["2023"], base), run, mode=WriteMode.OVERWRITE)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(overwrite, [(R2, 2), (R3, 3)]))

        seen = _by_year(_reader(store, layout).read())["2023"]
        # The newest run always survives and the oldest is gone, the middle one may remain
        assert 3 in seen and 1 not in seen
        assert seen in ([3], [2, 3])
