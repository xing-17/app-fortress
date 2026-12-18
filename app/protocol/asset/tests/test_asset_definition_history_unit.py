from __future__ import annotations

import polars as pl
import pytest

from app.protocol import (
    AssetDefinition,
    AssetDefinitionHistory,
    AssetLayout,
    AssetWrite,
    ColumnAnnotation,
    ColumnDefinition,
    Kind,
    Run,
)
from app.protocol._common.protocol_json import load_rows

R1 = Run(run_id="20240101T000000Z-00000001")
R2 = Run(run_id="20240102T000000Z-00000002")
R3 = Run(run_id="20240103T000000Z-00000003")
R4 = Run(run_id="20240104T000000Z-00000004")


@pytest.fixture
def layout():
    return AssetLayout(source="abs", dataset="cpi")


@pytest.fixture
def writer(storage, layout):
    return AssetWrite(
        storage,
        layout,
        ["year"],
        description="Consumer prices",
        frequency="month",
        column_annotations=[
            ColumnAnnotation(name="value", description="Index value", unit="pt"),
            ColumnAnnotation(name="ghost"),
        ],
    )


@pytest.fixture
def history(storage, layout):
    return AssetDefinitionHistory(storage, layout)


def _frame(year="2023", values=(1, 2)):
    return pl.DataFrame({"year": [year] * len(values), "value": list(values)})


class _SpyStorage:
    def __init__(self, inner):
        self.inner = inner
        self.calls: list[tuple[str, str]] = []

    def list_objects(self, path):
        self.calls.append(("list", path))
        return self.inner.list_objects(path)

    def get(self, location):
        self.calls.append(("get", location))
        return self.inner.get(location)

    def __getattr__(self, name):
        return getattr(self.inner, name)


class TestWrite:
    def test_the_first_run_writes_a_version_named_by_run_and_hash(self, writer, history, storage, layout):
        writer.write(_frame(), R1)
        definition = history.latest()
        assert [o.location for o in storage.list_objects(layout.kind_path(Kind.DEFINITIONS))] == [
            layout.definition_location(R1.run_id, definition.hash8)
        ]
        assert definition.run_id == R1.run_id

    def test_columns_are_sorted_by_name_and_hold_no_reserved_column(self, writer, history):
        writer.write(_frame(), R1)
        assert [c.name for c in history.latest().columns] == ["value", "year"]

    def test_dtypes(self, writer, history):
        writer.write(_frame(), R1)
        types = {c.name: c.dtype for c in history.latest().columns}
        assert types == {"year": "String", "value": "Int64"}

    def test_a_partition_column_is_a_string_whatever_the_df_holds(self, storage, layout):
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": [2023], "value": [1]}), R1)
        types = {c.name: c.dtype for c in AssetDefinitionHistory(storage, layout).latest().columns}
        assert types["year"] == "String"

    def test_annotations_fill_descriptions_and_units(self, writer, history):
        writer.write(_frame(), R1)
        columns = {c.name: c for c in history.latest().columns}
        assert (columns["value"].description, columns["value"].unit) == ("Index value", "pt")
        assert (columns["year"].description, columns["year"].unit) == ("", "")
        assert "ghost" not in columns

    def test_dataset_level_fields(self, writer, history):
        writer.write(_frame(), R1)
        definition = history.latest()
        assert (definition.source, definition.dataset) == ("abs", "cpi")
        assert definition.description == "Consumer prices"
        assert definition.frequency == "month"
        assert definition.partitions == ["year"]

    def test_stored_as_flat_json_one_row_per_column(self, writer, storage, layout, history):
        writer.write(_frame(), R1)
        rows = load_rows(storage.get(layout.definition_location(R1.run_id, history.latest().hash8)))
        assert [r["name"] for r in rows] == ["value", "year"]
        assert {r["partitions"] for r in rows} == {"year"}
        assert len({r["definition_hash"] for r in rows}) == 1

    def test_the_health_names_a_version(self, writer, history):
        health = writer.write(_frame(), R1)[0]
        assert health.definition_hash == history.latest().definition_hash

    def test_nothing_is_written_for_an_empty_df(self, writer, storage):
        writer.write(_frame(values=()), R1)
        assert storage.list_objects("") == []


class TestVersions:
    def test_an_unchanged_definition_writes_no_new_version(self, writer, history):
        writer.write(_frame(), R1)
        writer.write(_frame(), R2)
        writer.write(_frame(), R3)
        assert [v[0] for v in history.versions()] == [R1.run_id]

    def test_a_type_change_writes_a_new_version(self, storage, layout, history):
        AssetWrite(storage, layout, ["year"]).write(_frame(), R1)
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2023"], "value": [1.5]}), R2)
        assert [v[0] for v in history.versions()] == [R1.run_id, R2.run_id]
        assert history.latest().run_id == R2.run_id

    def test_documentation_changes_write_no_new_version(self, storage, layout, history):
        AssetWrite(storage, layout, ["year"]).write(_frame(), R1)
        AssetWrite(
            storage,
            layout,
            ["year"],
            description="new text",
            column_annotations=[ColumnAnnotation(name="value", description="new", unit="x")],
        ).write(_frame(), R2)
        assert [v[0] for v in history.versions()] == [R1.run_id]
        # The stored version keeps the text it was created with
        assert history.latest().description == ""

    def test_a_frequency_change_writes_a_new_version(self, storage, layout, history):
        AssetWrite(storage, layout, ["year"], frequency="month").write(_frame(), R1)
        AssetWrite(storage, layout, ["year"], frequency="year").write(_frame(), R2)
        assert len(history.versions()) == 2

    def test_a_partition_change_writes_a_new_version(self, storage, layout, history):
        AssetWrite(storage, layout, ["year"]).write(_frame(), R1)
        AssetWrite(storage, layout).write(pl.DataFrame({"value": [1]}), R2)
        assert len(history.versions()) == 2

    def test_going_back_to_an_old_definition_is_a_new_version(self, storage, layout, history):
        AssetWrite(storage, layout, ["year"]).write(_frame(), R1)
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2023"], "value": [1.5]}), R2)
        AssetWrite(storage, layout, ["year"]).write(_frame(), R3)
        versions = history.versions()
        assert [v[0] for v in versions] == [R1.run_id, R2.run_id, R3.run_id]
        assert versions[0][1] == versions[2][1] != versions[1][1]

    def test_a_run_started_again_with_another_schema_replaces_its_version(self, storage, layout, history):
        AssetWrite(storage, layout, ["year"]).write(_frame(), R1)
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2023"], "value": [1.5]}), R2)
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2023"], "value": ["x"]}), R2)
        versions = history.versions()
        assert [v[0] for v in versions] == [R1.run_id, R2.run_id]
        assert {c.name: c.dtype for c in history.latest().columns}["value"] == "String"

    def test_a_run_started_again_with_the_same_schema_keeps_its_version(self, writer, storage, history):
        writer.write(_frame(), R1)
        before = storage.list_objects("")
        writer.write(_frame(), R1)
        assert storage.list_objects("") == before

    def test_every_health_finds_its_version_by_the_short_hash(self, writer, history):
        h1 = writer.write(_frame(), R1)[0]
        h2 = writer.write(_frame(), R2)[0]
        assert h1.definition_hash[:8] == h2.definition_hash[:8] == history.versions()[0][1]


class TestHistory:
    def test_an_empty_history(self, history):
        assert history.versions() == []
        assert history.latest() is None
        assert not history.is_current(_definition())

    def test_is_current_compares_the_newest_version_only(self, writer, history, storage, layout):
        writer.write(_frame(), R1)
        current = history.latest()
        assert history.is_current(current)
        AssetWrite(storage, layout, ["year"]).write(pl.DataFrame({"year": ["2023"], "value": [1.5]}), R2)
        assert not history.is_current(current)

    def test_is_current_is_one_listing_and_no_read(self, writer, storage, layout):
        writer.write(_frame(), R1)
        definition = AssetDefinitionHistory(storage, layout).latest()
        spy = _SpyStorage(storage)
        assert AssetDefinitionHistory(spy, layout).is_current(definition)
        assert spy.calls == [("list", layout.kind_path(Kind.DEFINITIONS))]

    def test_versions_read_nothing(self, writer, storage, layout):
        writer.write(_frame(), R1)
        spy = _SpyStorage(storage)
        AssetDefinitionHistory(spy, layout).versions()
        assert [c[0] for c in spy.calls] == ["list"]

    def test_a_write_lists_the_definitions_once_when_nothing_changed(self, storage, layout):
        AssetWrite(storage, layout, ["year"]).write(_frame(), R1)
        spy = _SpyStorage(storage)
        AssetWrite(spy, layout, ["year"]).write(_frame(), R2)
        assert spy.calls.count(("list", layout.kind_path(Kind.DEFINITIONS))) == 1


def _definition():
    return AssetDefinition(
        source="abs", dataset="cpi", run_id=R4.run_id, columns=[ColumnDefinition(name="a", dtype="Int64")]
    )
