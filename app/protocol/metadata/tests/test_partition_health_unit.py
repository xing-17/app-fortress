from __future__ import annotations

import pytest

from app.protocol import ColumnQuality, PartitionHealth

RUN = "20240102T030405Z-0a1b2c3d"


class TestColumnQuality:
    @pytest.mark.parametrize("kwargs", [{"null_count": -1}, {"unique_count": -1}])
    def test_negative_counts_are_rejected(self, kwargs):
        with pytest.raises(ValueError):
            ColumnQuality(name="a", dtype="x", **kwargs)

    def test_round_trips_through_a_plain_dict(self):
        column = ColumnQuality(name="a", dtype="Int64", null_count=1, unique_count=2)
        assert ColumnQuality.from_dict(column.to_dict()) == column


class TestHealth:
    def _make(self, **kwargs):
        base = dict(
            location="a/b.parquet",
            run_id=RUN,
            rows=3,
            bytes=2,
            sha256="s",
            definition_hash="h",
            complete_rows=2,
            duplicate_rows=1,
            columns=[ColumnQuality(name="b", dtype="String"), ColumnQuality(name="a", dtype="Int64", null_count=1)],
        )
        base.update(kwargs)
        return PartitionHealth(**base)

    def test_columns_are_sorted_by_name(self):
        assert [c.name for c in self._make().columns] == ["a", "b"]

    @pytest.mark.parametrize("kwargs", [{"rows": -1}, {"bytes": -1}, {"complete_rows": -1}, {"duplicate_rows": -1}])
    def test_negative_counts_are_rejected(self, kwargs):
        with pytest.raises(ValueError):
            self._make(**kwargs)

    def test_quality_may_not_count_more_rows_than_the_file_has(self):
        with pytest.raises(ValueError, match="quality"):
            self._make(complete_rows=4)
        with pytest.raises(ValueError, match="quality"):
            self._make(duplicate_rows=4)

    def test_a_health_needs_a_column(self):
        with pytest.raises(ValueError, match="column"):
            self._make(columns=[])

    def test_run_id_must_be_well_formed(self):
        with pytest.raises(ValueError):
            self._make(run_id="x")

    def test_one_row_per_column_with_the_file_fields_repeated(self):
        rows = self._make().to_rows()
        assert [r["column"] for r in rows] == ["a", "b"]
        for row in rows:
            assert row["location"] == "a/b.parquet"
            assert row["run_id"] == RUN
            assert (row["rows"], row["bytes"], row["sha256"], row["definition_hash"]) == (3, 2, "s", "h")
            assert (row["complete_rows"], row["duplicate_rows"]) == (2, 1)
        assert (rows[0]["dtype"], rows[0]["null_count"], rows[0]["unique_count"]) == ("Int64", 1, 0)

    def test_rows_hold_scalars_only(self):
        for row in self._make().to_rows():
            assert all(isinstance(v, (str, int)) for v in row.values())

    def test_round_trips(self):
        health = self._make()
        assert PartitionHealth.from_rows(health.to_rows()) == health

    def test_no_rows_is_rejected(self):
        with pytest.raises(ValueError):
            PartitionHealth.from_rows([])

    def test_the_removed_fields_are_gone(self):
        health = self._make()
        assert not hasattr(health, "mode")
        assert not hasattr(health, "supersedes")
        assert not hasattr(health, "quality")
