from __future__ import annotations

from app.protocol import (
    COLUMN_RUN_DATETIME,
    COLUMN_RUN_ID,
    RESERVED_COLUMNS,
    RESERVED_PREFIX,
    EventLevel,
    Kind,
    Tier,
    WriteMode,
)


class TestConstant:
    def test_kind_values_are_the_directory_names(self):
        assert [k.value for k in Kind] == ["partitions", "health", "definitions", "runs"]

    def test_tier_values(self):
        assert [t.value for t in Tier] == ["origin", "compact"]

    def test_write_mode_values(self):
        assert [m.value for m in WriteMode] == ["append", "overwrite"]

    def test_event_level_values(self):
        assert [lv.value for lv in EventLevel] == ["info", "warning", "error"]


class TestReservedColumns:
    def test_names(self):
        assert RESERVED_COLUMNS == ("_frts_run_datetime", "_frts_run_id")
        assert (COLUMN_RUN_DATETIME, COLUMN_RUN_ID) == RESERVED_COLUMNS

    def test_all_carry_the_reserved_prefix(self):
        assert all(c.startswith(RESERVED_PREFIX) for c in RESERVED_COLUMNS)
