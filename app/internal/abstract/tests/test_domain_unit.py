from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

import pytest

from app.internal.abstract.domain import SECRET_MASK, IAbstractDomain, secret_field


class _Color(StrEnum):
    RED = "red"
    BLUE = "blue"


@dataclass(kw_only=True)
class _Inner(IAbstractDomain):
    label: str = "inner"


@dataclass(kw_only=True)
class _Sample(IAbstractDomain):
    value: str = "fallback"
    nullable: str | None = "default_nullable"


@dataclass(kw_only=True)
class _Rich(IAbstractDomain):
    color: _Color = _Color.RED
    when: datetime | None = None
    where: Path | None = None
    inner: _Inner = field(default_factory=_Inner)
    inners: list[_Inner] = field(default_factory=list)
    by_name: dict[str, _Inner] = field(default_factory=dict)
    colors: list[_Color] = field(default_factory=list)


@dataclass(kw_only=True)
class _WithSecret(IAbstractDomain):
    name: str
    token: str = secret_field(default="")


@dataclass(kw_only=True)
class _WithPrivate(IAbstractDomain):
    value: str = "x"
    _cursor: int = field(default=0, init=False, repr=False, compare=False)


@dataclass(kw_only=True, frozen=True)
class _Frozen(IAbstractDomain):
    value: str = "x"


class TestFromDictNone:
    def test_explicit_none_for_field_with_default_falls_back_to_default(self):
        assert _Sample.from_dict({"value": None}).value == "fallback"

    def test_explicit_none_for_nullable_field_is_kept(self):
        assert _Sample.from_dict({"nullable": None}).nullable is None

    def test_missing_key_uses_default(self):
        result = _Sample.from_dict({})
        assert result.value == "fallback"
        assert result.nullable == "default_nullable"


class TestFromDict:
    def test_plain_dict_builds_instance(self):
        result = _Sample.from_dict({"value": "a"})
        assert isinstance(result, _Sample)
        assert result.value == "a"

    def test_existing_instance_returns_same_object(self):
        instance = _Sample(value="a")
        assert _Sample.from_dict(instance) is instance

    def test_extra_keys_are_ignored(self):
        result = _Sample.from_dict({"value": "a", "unknown_field": "x"})
        assert not hasattr(result, "unknown_field")

    def test_non_dict_raises_type_error(self):
        with pytest.raises(TypeError):
            _Sample.from_dict("not a dict")  # type: ignore[arg-type]

    def test_missing_required_field_raises_type_error(self):
        with pytest.raises(TypeError):
            _WithSecret.from_dict({})

    def test_enum_datetime_path_and_nested_are_rebuilt(self):
        result = _Rich.from_dict(
            {
                "color": "blue",
                "when": "2026-01-02T03:04:05+00:00",
                "where": "/tmp/x",
                "inner": {"label": "a"},
                "inners": [{"label": "b"}],
                "by_name": {"k": {"label": "c"}},
                "colors": ["red", "blue"],
            }
        )
        assert result.color is _Color.BLUE
        assert result.when == datetime.fromisoformat("2026-01-02T03:04:05+00:00")
        assert result.where == Path("/tmp/x")
        assert result.inner == _Inner(label="a")
        assert result.inners == [_Inner(label="b")]
        assert result.by_name == {"k": _Inner(label="c")}
        assert result.colors == [_Color.RED, _Color.BLUE]

    def test_invalid_enum_value_raises_value_error(self):
        with pytest.raises(ValueError):
            _Rich.from_dict({"color": "green"})

    def test_export_round_trips(self):
        original = _Rich(color=_Color.BLUE, when=datetime(2026, 1, 2), inners=[_Inner(label="z")])
        assert _Rich.from_dict(original.export()) == original


class TestFrozen:
    def test_frozen_subclass_rejects_assignment(self):
        instance = _Frozen()
        with pytest.raises(AttributeError):
            instance.value = "y"  # type: ignore[misc]


class TestClsName:
    def test_cls_name_returns_lowercased_class_name(self):
        assert _Sample(value="a").cls_name == "_sample"


class TestSha256:
    def test_stable_for_same_content(self):
        assert _Sample(value="a").sha256() == _Sample(value="a").sha256()

    def test_differs_for_different_content(self):
        assert _Sample(value="a").sha256() != _Sample(value="b").sha256()


class TestClone:
    def test_clone_without_updates_is_equal_but_distinct(self):
        instance = _Sample(value="a")
        cloned = instance.clone()
        assert cloned is not instance
        assert cloned == instance

    def test_clone_with_updates_overrides_fields(self):
        instance = _Sample(value="a")
        cloned = instance.clone(value="b")
        assert cloned.value == "b"
        assert instance.value == "a"

    def test_clone_is_deep(self):
        instance = _Rich(inners=[_Inner(label="a")])
        cloned = instance.clone()
        cloned.inners[0].label = "changed"
        assert instance.inners[0].label == "a"


class TestPrivateField:
    def test_clone_carries_private_state_over(self):
        instance = _WithPrivate()
        instance._cursor = 5
        assert instance.clone(value="y")._cursor == 5

    def test_export_leaves_private_field_out(self):
        assert _WithPrivate().export() == {"value": "x"}

    def test_from_dict_ignores_private_field(self):
        assert _WithPrivate.from_dict({"value": "y", "_cursor": 9})._cursor == 0


class TestExportDescribe:
    def test_export_returns_plain_dict(self):
        assert _Sample(value="a").export() == {"value": "a", "nullable": "default_nullable"}

    def test_export_converts_enum_datetime_path_and_nested(self):
        exported = _Rich(color=_Color.BLUE, when=datetime(2026, 1, 2), where=Path("/tmp/x"), inners=[_Inner()]).export()
        assert exported["color"] == "blue"
        assert exported["when"] == "2026-01-02T00:00:00"
        assert exported["where"] == "/tmp/x"
        assert exported["inners"] == [{"label": "inner"}]
        json.dumps(exported)

    def test_secret_field_is_masked_in_export_and_hidden_in_repr(self):
        instance = _WithSecret(name="n", token="hunter2")
        assert instance.export()["token"] == SECRET_MASK
        assert "hunter2" not in repr(instance)
        assert "hunter2" not in instance.describe()

    def test_describe_returns_sorted_json_string(self):
        instance = _Sample(value="a")
        assert json.loads(instance.describe()) == instance.export()
