from __future__ import annotations

import pytest

from app.protocol import AssetLayout, AssetLayoutParse, Kind, Tier

RUN = "20240102T030405Z-0a1b2c3d"
BASE = "sources/abs/datasets/cpi"


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


class TestParse:
    def test_value_may_hold_an_equal_sign_and_a_space(self, layout):
        location = layout.data_location({"name": "a=b c"}, RUN)
        assert AssetLayoutParse.parse(location).partitions == {"name": "a=b c"}

    def test_round_trips_a_data_location(self, layout):
        parsed = AssetLayoutParse.parse(layout.data_location({"year": "2024", "month": "01"}, RUN))
        assert (parsed.source, parsed.dataset, parsed.kind, parsed.tier) == ("abs", "cpi", Kind.PARTITIONS, Tier.ORIGIN)
        assert parsed.partitions == {"year": "2024", "month": "01"}
        assert parsed.partition == "year=2024/month=01"
        assert parsed.run_id == RUN

    def test_a_dataset_without_partitions_has_an_empty_partition(self, layout):
        parsed = AssetLayoutParse.parse(layout.data_location({}, RUN))
        assert (parsed.partitions, parsed.partition) == ({}, "")

    def test_round_trips_a_health_location(self, layout):
        parsed = AssetLayoutParse.parse(layout.health_location(layout.data_location({"year": "2024"}, RUN)))
        assert (parsed.kind, parsed.run_id, parsed.partitions) == (Kind.HEALTH, RUN, {"year": "2024"})

    def test_parses_the_compact_tier(self):
        compact = AssetLayout(source="abs", dataset="cpi", tier=Tier.COMPACT)
        location = compact.compact_location(RUN, 3)
        parsed = AssetLayoutParse.parse(location)
        assert (parsed.kind, parsed.tier, parsed.run_id, parsed.partitions) == (Kind.PARTITIONS, Tier.COMPACT, RUN, {})
        parsed = AssetLayoutParse.parse(compact.health_location(location))
        assert (parsed.kind, parsed.tier, parsed.run_id) == (Kind.HEALTH, Tier.COMPACT, RUN)

    def test_round_trips_a_definition_location(self, layout):
        parsed = AssetLayoutParse.parse(layout.definition_location(RUN, "0a1b2c3d"))
        assert (parsed.kind, parsed.run_id, parsed.hash8, parsed.tier) == (Kind.DEFINITIONS, RUN, "0a1b2c3d", None)
        assert parsed.partitions == {}

    @pytest.mark.parametrize("name", ["run_location", "files_location", "events_location"])
    def test_round_trips_a_run_location(self, layout, name):
        parsed = AssetLayoutParse.parse(getattr(layout, name)(RUN))
        assert (parsed.kind, parsed.run_id, parsed.tier) == (Kind.RUNS, RUN, None)

    @pytest.mark.parametrize(
        "location",
        [
            "",
            "sources/abs/datasets/cpi",
            f"{BASE}/origin/partitions",
            f"{BASE}/origin/other/{RUN}.parquet",
            f"{BASE}/origin/partitions/year=2024/notarun.parquet",
            f"{BASE}/origin/partitions/2024/{RUN}.parquet",
            f"{BASE}/origin/partitions/year=/{RUN}.parquet",
            f"{BASE}/origin/partitions/year=2024/{RUN}.csv",
            f"{BASE}/origin/partitions/year=2024/{RUN}-001.parquet",
            f"{BASE}/origin/health/year=2024/{RUN}.parquet",
            f"{BASE}/origin/definitions/{RUN}-0a1b2c3d.json",
            f"{BASE}/definitions/year=2024/{RUN}-0a1b2c3d.json",
            f"{BASE}/definitions/{RUN}.json",
            f"{BASE}/runs/{RUN}.json",
            f"{BASE}/runs/2024-01/{RUN}.json",
            f"{BASE}/runs/year=2024/month=01/day=02/{RUN}.json",
            f"{BASE}/runs/date=2024-01-03/{RUN}.json",
            f"{BASE}/runs/date=2024-01-02/{RUN}.txt",
            f"{BASE}/compact/partitions/{RUN}.parquet",
            f"{BASE}/compact/partitions/{RUN}-1.parquet",
            f"{BASE}/compact/partitions/year=2024/{RUN}-00001.parquet",
            f"{BASE}/compact/health/{RUN}-00001.parquet",
            f"{BASE}/compact/snapshot.json",
            f"{BASE}/origin/partitions/{RUN}-00001.parquet",
            f"abs/cpi/origin/partitions/{RUN}.parquet",
            f"sources/_logs/datasets/cpi/origin/partitions/{RUN}.parquet",
        ],
    )
    def test_rejects_locations_outside_the_protocol(self, location):
        with pytest.raises(ValueError):
            AssetLayoutParse.parse(location)
