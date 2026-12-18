from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.protocol._common.protocol_json import dump_rows, from_iso, load_rows, to_iso

AT = datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


class TestIso:
    def test_fixed_width_utc(self):
        assert to_iso(AT) == "2024-01-02T03:04:05.000000Z"

    def test_microseconds_are_kept(self):
        assert to_iso(AT.replace(microsecond=7)) == "2024-01-02T03:04:05.000007Z"

    def test_aware_time_is_converted_to_utc(self):
        assert to_iso(datetime(2024, 1, 2, 11, 4, 5, tzinfo=timezone(timedelta(hours=8)))) == to_iso(AT)

    def test_round_trips(self):
        assert from_iso(to_iso(AT)) == AT

    def test_naive_time_is_rejected(self):
        with pytest.raises(ValueError, match="timezone"):
            to_iso(datetime(2024, 1, 2))


class TestRows:
    def test_round_trips_with_non_ascii_text(self):
        rows = [{"a": "中文", "b": 1, "c": None, "d": 1.5, "e": True}]
        data = dump_rows(rows)
        assert "中文" in data.decode("utf-8")
        assert load_rows(data) == rows

    def test_nested_values_are_rejected(self):
        with pytest.raises(ValueError, match="scalar"):
            dump_rows([{"a": [1]}])
        with pytest.raises(ValueError, match="scalar"):
            dump_rows([{"a": {"b": 1}}])

    @pytest.mark.parametrize("data", [b"{}", b"[1]", b'"x"'])
    def test_only_an_array_of_objects_loads(self, data):
        with pytest.raises(ValueError):
            load_rows(data)
