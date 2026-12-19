from __future__ import annotations

import pytest

from app.protocol import AssetLayout, Kind, Tier

RUN = "20240102T030405Z-0a1b2c3d"
BASE = "sources/abs/datasets/cpi"


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


class TestNames:
    @pytest.mark.parametrize("name", ["abs", "psi_week", "a1", "0abc"])
    def test_valid_names_are_accepted(self, name):
        assert AssetLayout(source=name, dataset=name).source == name

    @pytest.mark.parametrize("name", ["", "_logs", "_x", "Abs", "a/b", "a b", "a-b", "..", "a.b"])
    def test_invalid_source_is_rejected(self, name):
        with pytest.raises(ValueError):
            AssetLayout(source=name, dataset="cpi")

    @pytest.mark.parametrize("name", ["", "_x", "A", "a/b", ".."])
    def test_invalid_dataset_is_rejected(self, name):
        with pytest.raises(ValueError):
            AssetLayout(source="abs", dataset=name)

    def test_default_tier_is_origin(self, layout):
        assert layout.tier is Tier.ORIGIN


class TestPaths:
    def test_folders(self, layout):
        assert layout.dataset_path() == BASE
        assert layout.tier_path() == f"{BASE}/origin"
        assert layout.kind_path(Kind.PARTITIONS) == f"{BASE}/origin/partitions"
        assert layout.kind_path(Kind.HEALTH) == f"{BASE}/origin/health"

    def test_definitions_and_runs_sit_beside_the_tiers(self, layout):
        compact = AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT)
        assert layout.kind_path(Kind.DEFINITIONS) == f"{BASE}/definitions"
        assert compact.kind_path(Kind.DEFINITIONS) == f"{BASE}/definitions"
        assert layout.kind_path(Kind.RUNS) == compact.kind_path(Kind.RUNS) == f"{BASE}/runs"

    def test_compact_tier_folder(self):
        compact = AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT)
        assert compact.kind_path(Kind.PARTITIONS) == f"{BASE}/compact/partitions"

    def test_partition_path_keeps_partition_order(self, layout):
        assert layout.partition_path({"year": "2024", "month": "01"}) == f"{BASE}/origin/partitions/year=2024/month=01"
        assert layout.partition_path({}, Kind.HEALTH) == f"{BASE}/origin/health"

    @pytest.mark.parametrize("kind", [Kind.DEFINITIONS, Kind.RUNS])
    def test_partition_path_of_a_kind_without_partitions_is_rejected(self, layout, kind):
        with pytest.raises(ValueError):
            layout.partition_path({"year": "1"}, kind)

    def test_run_path(self, layout):
        assert layout.run_path("2024-01-02") == f"{BASE}/runs/date=2024-01-02"

    @pytest.mark.parametrize(
        "day", ["", "2024-01", "2024-1-2", "2024-13-01", "2024-00-01", "2024-02-30", "24-01-02", "2024/01/02", None]
    )
    def test_invalid_day_is_rejected(self, layout, day):
        with pytest.raises(ValueError):
            layout.run_path(day)


class TestLocations:
    def test_data_location_keeps_partition_order(self, layout):
        location = layout.data_location({"year": "2024", "month": "01"}, RUN)
        assert location == f"{BASE}/origin/partitions/year=2024/month=01/{RUN}.parquet"

    def test_data_location_without_partitions(self, layout):
        assert layout.data_location({}, RUN) == f"{BASE}/origin/partitions/{RUN}.parquet"

    def test_invalid_run_id_is_rejected(self, layout):
        with pytest.raises(ValueError):
            layout.data_location({}, "run1")

    @pytest.mark.parametrize("value", ["", ".", "..", "a/b", "a\\b", "a\x00b"])
    def test_unsafe_partition_value_is_rejected(self, layout, value):
        with pytest.raises(ValueError):
            layout.data_location({"year": value}, RUN)

    @pytest.mark.parametrize("key", ["", "_x", "Year", "a/b", "a=b"])
    def test_invalid_partition_key_is_rejected(self, layout, key):
        with pytest.raises(ValueError):
            layout.data_location({key: "1"}, RUN)

    def test_health_location_swaps_the_partitions_segment_and_the_extension(self, layout):
        data = layout.data_location({"year": "2024"}, RUN)
        assert layout.health_location(data) == f"{BASE}/origin/health/year=2024/{RUN}.json"

    def test_health_location_only_swaps_the_kind_segment(self, layout):
        data = layout.data_location({"partitions": "partitions"}, RUN)
        assert layout.health_location(data) == f"{BASE}/origin/health/partitions=partitions/{RUN}.json"

    def test_health_location_of_a_foreign_location_is_rejected(self, layout):
        with pytest.raises(ValueError):
            layout.health_location(f"sources/other/datasets/cpi/origin/partitions/{RUN}.parquet")
        with pytest.raises(ValueError):
            layout.health_location(f"{BASE}/origin/partitions/{RUN}.csv")

    def test_definition_location(self, layout):
        assert layout.definition_location(RUN, "0a1b2c3d") == f"{BASE}/definitions/{RUN}-0a1b2c3d.json"

    @pytest.mark.parametrize("hash8", ["", "0a1b2c3", "0A1B2C3D", "xyz12345", None])
    def test_invalid_hash_is_rejected(self, layout, hash8):
        with pytest.raises(ValueError):
            layout.definition_location(RUN, hash8)

    def test_run_locations_sit_in_the_day_of_the_run(self, layout):
        _day = f"{BASE}/runs/date=2024-01-02"
        assert layout.run_location(RUN) == f"{_day}/{RUN}.json"
        assert layout.files_location(RUN) == f"{_day}/{RUN}.files.json"
        assert layout.events_location(RUN) == f"{_day}/{RUN}.events.json"


class TestCompactLocations:
    @pytest.fixture
    def compact(self):
        return AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT)

    def test_compact_location_has_no_partition_folder(self, compact):
        assert compact.compact_location(RUN, 0) == f"{BASE}/compact/partitions/{RUN}-00000.parquet"
        assert compact.compact_location(RUN, 12) == f"{BASE}/compact/partitions/{RUN}-00012.parquet"

    def test_health_of_a_compact_file(self, compact):
        location = compact.compact_location(RUN, 7)
        assert compact.health_location(location) == f"{BASE}/compact/health/{RUN}-00007.json"

    def test_snapshot_location(self, compact):
        assert compact.snapshot_location() == f"{BASE}/compact/snapshot.json"

    def test_origin_has_neither(self, layout):
        with pytest.raises(ValueError):
            layout.compact_location(RUN, 0)
        with pytest.raises(ValueError):
            layout.snapshot_location()

    @pytest.mark.parametrize("seq", [-1, 100_000, 1.5, "1", True, None])
    def test_invalid_sequence_is_rejected(self, compact, seq):
        with pytest.raises(ValueError):
            compact.compact_location(RUN, seq)

    def test_invalid_run_id_is_rejected(self, compact):
        with pytest.raises(ValueError):
            compact.compact_location("run1", 0)
