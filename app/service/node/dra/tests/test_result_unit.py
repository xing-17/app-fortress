from __future__ import annotations

import dataclasses

import pytest

from app.service.node.dra import (
    DRAColumnDefinition,
    DRADataResult,
    DRADefinitionResult,
)


class TestDRAColumnDefinition:
    def test_nullable_defaults_to_true(self):
        column = DRAColumnDefinition(name="id", type="BIGINT")
        assert column.nullable is True

    @pytest.mark.parametrize("field", ["name", "type"])
    def test_required_fields(self, field):
        kwargs = {"name": "id", "type": "BIGINT"}
        del kwargs[field]
        with pytest.raises(TypeError):
            DRAColumnDefinition(**kwargs)

    def test_is_frozen(self):
        column = DRAColumnDefinition(name="id", type="BIGINT")
        with pytest.raises(dataclasses.FrozenInstanceError):
            column.nullable = False


class TestDRADefinitionResult:
    def test_columns_are_required(self):
        with pytest.raises(TypeError):
            DRADefinitionResult(dataset="src.ds")

    def test_from_dict_rebuilds_the_columns(self):
        result = DRADefinitionResult.from_dict(
            {"dataset": "src.ds", "columns": [{"name": "id", "type": "BIGINT", "nullable": False}]}
        )
        assert isinstance(result.columns[0], DRAColumnDefinition)
        assert result.columns[0].nullable is False
        assert result.partitions == []

    def test_export_is_plain_json(self):
        result = DRADefinitionResult(
            dataset="src.ds",
            columns=[DRAColumnDefinition(name="id", type="BIGINT")],
            partitions=["date"],
        )
        assert result.export() == {
            "dataset": "src.ds",
            "columns": [{"name": "id", "type": "BIGINT", "nullable": True}],
            "partitions": ["date"],
        }


class TestDRADataResult:
    def _kwargs(self, **overrides):
        kwargs = {"columns": ["a"], "types": ["BIGINT"], "rows": [[1], [2]]}
        kwargs.update(overrides)
        return kwargs

    def test_defaults(self):
        result = DRADataResult(**self._kwargs())
        assert result.truncated is False
        assert result.truncated_by is None
        assert result.elapsed_ms == 0.0

    @pytest.mark.parametrize("field", ["columns", "types", "rows"])
    def test_required_fields(self, field):
        kwargs = self._kwargs()
        del kwargs[field]
        with pytest.raises(TypeError):
            DRADataResult(**kwargs)

    def test_rows_may_hold_mixed_types(self):
        result = DRADataResult(**self._kwargs(rows=[[1, "x", None, 1.5]]))
        assert result.rows == [[1, "x", None, 1.5]]

    def test_from_dict_round_trips_an_export(self):
        result = DRADataResult(**self._kwargs(truncated=True, truncated_by="rows", elapsed_ms=1.5))
        assert DRADataResult.from_dict(result.export()) == result

    def test_is_frozen(self):
        result = DRADataResult(**self._kwargs())
        with pytest.raises(dataclasses.FrozenInstanceError):
            result.truncated = True
