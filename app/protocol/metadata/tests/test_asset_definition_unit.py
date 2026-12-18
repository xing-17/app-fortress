from __future__ import annotations

import pytest

from app.protocol import AssetDefinition, ColumnDefinition

RUN = "20240102T030405Z-0a1b2c3d"


def _make(**kwargs):
    base = dict(
        source="abs",
        dataset="cpi",
        run_id=RUN,
        columns=[ColumnDefinition(name="a", dtype="Int64"), ColumnDefinition(name="b", dtype="String")],
    )
    base.update(kwargs)
    return AssetDefinition(**base)


class TestColumnDefinition:
    def test_defaults(self):
        column = ColumnDefinition(name="a", dtype="Int64")
        assert (column.description, column.unit) == ("", "")

    def test_is_frozen(self):
        with pytest.raises(Exception):
            ColumnDefinition(name="a", dtype="Int64").name = "b"


class TestDefinitionValidation:
    def test_needs_a_column(self):
        with pytest.raises(ValueError, match="column"):
            _make(columns=[])

    def test_column_names_are_unique(self):
        with pytest.raises(ValueError, match="unique"):
            _make(columns=[ColumnDefinition(name="a", dtype="Int64"), ColumnDefinition(name="a", dtype="String")])

    def test_run_id_must_be_well_formed(self):
        with pytest.raises(ValueError):
            _make(run_id="x")

    def test_columns_are_sorted_by_name(self):
        definition = _make(
            columns=[ColumnDefinition(name="b", dtype="String"), ColumnDefinition(name="a", dtype="Int64")]
        )
        assert [c.name for c in definition.columns] == ["a", "b"]


class TestHash:
    def test_hash_is_a_stable_hex_digest(self):
        assert _make().definition_hash == _make().definition_hash
        assert len(_make().definition_hash) == 64
        assert _make().hash8 == _make().definition_hash[:8]

    def test_column_order_changes_no_hash(self):
        swapped = _make(columns=[ColumnDefinition(name="b", dtype="String"), ColumnDefinition(name="a", dtype="Int64")])
        assert swapped.definition_hash == _make().definition_hash

    def test_a_type_change_changes_the_hash(self):
        changed = _make(
            columns=[ColumnDefinition(name="a", dtype="Float64"), ColumnDefinition(name="b", dtype="String")]
        )
        assert changed.definition_hash != _make().definition_hash

    def test_a_new_column_changes_the_hash(self):
        extra = _make(columns=_make().columns + [ColumnDefinition(name="c", dtype="Int64")])
        assert extra.definition_hash != _make().definition_hash

    def test_partitions_and_frequency_change_the_hash(self):
        base = _make().definition_hash
        assert _make(partitions=["year"]).definition_hash != base
        assert _make(frequency="month").definition_hash != base

    def test_partition_order_matters(self):
        assert _make(partitions=["a", "b"]).definition_hash != _make(partitions=["b", "a"]).definition_hash

    def test_documentation_changes_no_hash(self):
        documented = _make(
            description="Prices",
            columns=[
                ColumnDefinition(name="a", dtype="Int64", description="Index", unit="pt"),
                ColumnDefinition(name="b", dtype="String"),
            ],
        )
        assert documented.definition_hash == _make().definition_hash

    def test_the_run_changes_no_hash(self):
        assert _make(run_id="20250101T000000Z-ffffffff").definition_hash == _make().definition_hash


class TestRows:
    def test_one_row_per_column_sorted_by_name(self):
        rows = _make(
            columns=[ColumnDefinition(name="b", dtype="String"), ColumnDefinition(name="a", dtype="Int64")]
        ).to_rows()
        assert [r["name"] for r in rows] == ["a", "b"]

    def test_dataset_fields_repeat_on_every_row(self):
        definition = _make(partitions=["year", "month"], frequency="month", description="Prices")
        for row in definition.to_rows():
            assert row["run_id"] == RUN
            assert row["definition_hash"] == definition.definition_hash
            assert (row["source"], row["dataset"]) == ("abs", "cpi")
            assert row["dataset_description"] == "Prices"
            assert row["frequency"] == "month"
            assert row["partitions"] == "year,month"

    def test_rows_hold_scalars_only(self):
        for row in _make(partitions=["year"]).to_rows():
            assert all(isinstance(v, str) for v in row.values())

    def test_round_trips(self):
        definition = _make(
            partitions=["year", "month"],
            frequency="month",
            description="Prices",
            columns=[
                ColumnDefinition(name="b", dtype="String", description="Label"),
                ColumnDefinition(name="a", dtype="Int64", unit="pt"),
            ],
        )
        assert AssetDefinition.from_rows(definition.to_rows()) == definition

    def test_no_partitions_is_an_empty_string(self):
        assert _make().to_rows()[0]["partitions"] == ""
        assert AssetDefinition.from_rows(_make().to_rows()).partitions == []

    def test_null_text_becomes_empty(self):
        rows = _make().to_rows()
        for row in rows:
            row.update(dataset_description=None, frequency=None, partitions=None, description=None, unit=None)
        rebuilt = AssetDefinition.from_rows(rows)
        assert (rebuilt.description, rebuilt.frequency, rebuilt.partitions) == ("", "", [])

    def test_no_rows_is_rejected(self):
        with pytest.raises(ValueError):
            AssetDefinition.from_rows([])

    def test_the_removed_fields_are_gone(self):
        definition = _make()
        assert not hasattr(definition, "first_seen")
        assert not hasattr(definition, "schema_hash")
        assert "first_seen" not in definition.to_rows()[0]
