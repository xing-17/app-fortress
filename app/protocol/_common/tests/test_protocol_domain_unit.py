from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, field
from datetime import date, datetime, timezone
from enum import StrEnum

import pytest
from mashumaro.exceptions import MissingField

from app.protocol._common.protocol_domain import IProtocolDomain


class Color(StrEnum):
    RED = "red"
    BLUE = "blue"


@dataclass(kw_only=True, frozen=True)
class Inner(IProtocolDomain):
    n: int = 0


@dataclass(kw_only=True, frozen=True)
class Outer(IProtocolDomain):
    name: str
    color: Color = Color.RED
    inner: Inner | None = None
    items: list[Inner] = field(default_factory=list)
    tags: dict[str, Inner] = field(default_factory=dict)
    at: datetime | None = None
    day: date | None = None
    note: str | None = "x"


AT = datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


class TestFromDict:
    def test_builds_instance(self):
        assert Outer.from_dict({"name": "a"}) == Outer(name="a")

    def test_unknown_keys_are_ignored(self):
        assert Outer.from_dict({"name": "a", "unknown": 1}) == Outer(name="a")

    def test_none_falls_back_to_default(self):
        assert Outer.from_dict({"name": "a", "color": None, "items": None}) == Outer(name="a")

    def test_none_falls_back_to_default_in_nested_records(self):
        result = Outer.from_dict({"name": "a", "inner": {"n": None}, "items": [{"n": None}]})
        assert result.inner == Inner(n=0)
        assert result.items == [Inner(n=0)]

    def test_none_is_kept_when_the_field_accepts_it(self):
        assert Outer.from_dict({"name": "a", "note": None}).note is None

    def test_missing_required_field_raises(self):
        with pytest.raises(MissingField):
            Outer.from_dict({})

    def test_rebuilds_nested_enum_and_time(self):
        result = Outer.from_dict(
            {
                "name": "a",
                "color": "blue",
                "inner": {"n": 1},
                "items": [{"n": 2}],
                "tags": {"k": {"n": 3}},
                "at": AT.isoformat(),
                "day": "2024-01-02",
            }
        )
        assert result.color is Color.BLUE
        assert result.inner == Inner(n=1)
        assert result.items == [Inner(n=2)]
        assert result.tags == {"k": Inner(n=3)}
        assert result.at == AT
        assert result.day == date(2024, 1, 2)

    def test_validation_still_runs(self):
        @dataclass(kw_only=True, frozen=True)
        class Positive(IProtocolDomain):
            n: int

            def __post_init__(self) -> None:
                if self.n < 0:
                    raise ValueError("negative")

        with pytest.raises(ValueError, match="negative"):
            Positive.from_dict({"n": -1})


class TestToDict:
    def test_returns_plain_values(self):
        result = Outer(name="a", color=Color.BLUE, inner=Inner(n=1), items=[Inner(n=2)], at=AT, day=date(2024, 1, 2))
        assert result.to_dict() == {
            "name": "a",
            "color": "blue",
            "inner": {"n": 1},
            "items": [{"n": 2}],
            "tags": {},
            "at": AT.isoformat(),
            "day": "2024-01-02",
            "note": "x",
        }

    def test_round_trips(self):
        original = Outer(name="a", color=Color.BLUE, inner=Inner(n=1), items=[Inner(n=2)], at=AT, day=date(2024, 1, 2))
        assert Outer.from_dict(original.to_dict()) == original

    def test_non_ascii_text_is_kept(self):
        assert Outer(name="成交额").to_dict()["name"] == "成交额"


class TestClone:
    def test_applies_updates_without_touching_the_original(self):
        original = Outer(name="a")
        result = original.clone(name="b")
        assert (result.name, original.name) == ("b", "a")

    def test_does_not_share_mutable_fields(self):
        original = Outer(name="a", items=[Inner(n=1)])
        result = original.clone()
        assert result.items == original.items
        assert result.items is not original.items

    def test_stays_frozen(self):
        with pytest.raises(FrozenInstanceError):
            Outer(name="a").clone().name = "b"
