from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from app.protocol import ColumnAnnotation as ExportedColumnDesc
from app.protocol.metadata.column_annotation import ColumnAnnotation


class TestColumnDescConstruction:
    def test_name_is_required(self):
        with pytest.raises(TypeError):
            ColumnAnnotation()

    def test_description_and_unit_default_to_empty(self):
        result = ColumnAnnotation(name="a")
        assert result.name == "a"
        assert result.description == ""
        assert result.unit == ""

    def test_all_fields_are_kept(self):
        result = ColumnAnnotation(name="a", description="Weight", unit="kg")
        assert (result.name, result.description, result.unit) == ("a", "Weight", "kg")

    def test_none_falls_back_to_default_through_from_dict(self):
        result = ColumnAnnotation.from_dict({"name": "a", "description": None, "unit": None})
        assert result.description == ""
        assert result.unit == ""

    def test_extra_fields_are_ignored_through_from_dict(self):
        result = ColumnAnnotation.from_dict({"name": "a", "unknown": 1})
        assert not hasattr(result, "unknown")

    def test_is_exported_from_package(self):
        assert ExportedColumnDesc is ColumnAnnotation


class TestColumnDescFrozen:
    @pytest.mark.parametrize("field", ["name", "description", "unit"])
    def test_assignment_is_rejected(self, field):
        result = ColumnAnnotation(name="a")
        with pytest.raises(FrozenInstanceError):
            setattr(result, field, "x")
        assert result.name == "a"

    def test_is_hashable(self):
        first = ColumnAnnotation(name="a", description="d", unit="u")
        second = ColumnAnnotation(name="a", description="d", unit="u")
        assert len({first, second}) == 1

    def test_equal_by_value(self):
        assert ColumnAnnotation(name="a", unit="kg") == ColumnAnnotation(name="a", unit="kg")
        assert ColumnAnnotation(name="a", unit="kg") != ColumnAnnotation(name="a", unit="g")


class TestColumnDescBehavior:
    def test_from_dict_builds_instance(self):
        result = ColumnAnnotation.from_dict({"name": "a", "unit": "kg"})
        assert result == ColumnAnnotation(name="a", unit="kg")

    def test_to_dict_returns_plain_dict(self):
        result = ColumnAnnotation(name="a", description="Weight", unit="kg").to_dict()
        assert result == {"name": "a", "description": "Weight", "unit": "kg"}

    def test_to_dict_round_trips(self):
        original = ColumnAnnotation(name="a", description="Weight", unit="kg")
        assert ColumnAnnotation.from_dict(original.to_dict()) == original

    def test_clone_applies_updates_without_touching_original(self):
        original = ColumnAnnotation(name="a", unit="kg")
        result = original.clone(unit="g")
        assert result.unit == "g"
        assert original.unit == "kg"

    def test_non_ascii_text_is_kept(self):
        result = ColumnAnnotation(name="a", description="成交额", unit="万元")
        assert result.to_dict()["description"] == "成交额"
