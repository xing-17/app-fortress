from __future__ import annotations

import os

from app.internal.util.environ import IEnviron


class TestIEnvironGetVariable:
    def test_get_existing_variable_returns_value(self, monkeypatch):
        monkeypatch.setenv("FORTRESS_TEST_VAR", "hello")
        result = IEnviron.get_variable("FORTRESS_TEST_VAR")
        assert result == "hello"

    def test_get_missing_variable_returns_none_by_default(self, monkeypatch):
        monkeypatch.delenv("FORTRESS_TEST_MISSING", raising=False)
        result = IEnviron.get_variable("FORTRESS_TEST_MISSING")
        assert result is None

    def test_get_missing_variable_returns_default(self, monkeypatch):
        monkeypatch.delenv("FORTRESS_TEST_MISSING", raising=False)
        result = IEnviron.get_variable("FORTRESS_TEST_MISSING", default="fallback")
        assert result == "fallback"

    def test_get_existing_variable_ignores_default(self, monkeypatch):
        monkeypatch.setenv("FORTRESS_TEST_VAR", "hello")
        result = IEnviron.get_variable("FORTRESS_TEST_VAR", default="fallback")
        assert result == "hello"

    def test_get_variable_with_none_name_returns_default(self):
        result = IEnviron.get_variable(None, default="fallback")
        assert result == "fallback"


class TestIEnvironSetVariable:
    def test_set_variable_creates_new_variable(self, monkeypatch):
        monkeypatch.delenv("FORTRESS_TEST_NEW", raising=False)
        IEnviron.set_variable("FORTRESS_TEST_NEW", "value")
        assert os.environ["FORTRESS_TEST_NEW"] == "value"

    def test_set_variable_overwrites_existing_variable(self, monkeypatch):
        monkeypatch.setenv("FORTRESS_TEST_VAR", "old")
        IEnviron.set_variable("FORTRESS_TEST_VAR", "new")
        assert os.environ["FORTRESS_TEST_VAR"] == "new"

    def test_set_then_get_round_trip(self, monkeypatch):
        monkeypatch.delenv("FORTRESS_TEST_ROUNDTRIP", raising=False)
        IEnviron.set_variable("FORTRESS_TEST_ROUNDTRIP", "value")
        assert IEnviron.get_variable("FORTRESS_TEST_ROUNDTRIP") == "value"


class TestIEnvironLoadDotenv:
    def test_missing_file_returns_zero(self, tmp_path):
        assert IEnviron.load_dotenv(tmp_path / ".env") == 0

    def test_loads_plain_quoted_export_and_skips_comments(self, tmp_path, monkeypatch):
        for _n in ("FT_A", "FT_B", "FT_C", "FT_D"):
            monkeypatch.delenv(_n, raising=False)
        _f = tmp_path / ".env"
        _f.write_text(
            "# comment\n\nFT_A=plain\nFT_B='quoted # kept'\nexport FT_C = spaced # trailing\nnot a line\nFT_D=a=b\n",
            encoding="utf-8",
        )
        assert IEnviron.load_dotenv(_f) == 4
        assert os.environ["FT_A"] == "plain"
        assert os.environ["FT_B"] == "quoted # kept"
        assert os.environ["FT_C"] == "spaced"
        assert os.environ["FT_D"] == "a=b"
        for _n in ("FT_A", "FT_B", "FT_C", "FT_D"):
            monkeypatch.delenv(_n)

    def test_existing_variable_wins(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FT_A", "from-env")
        _f = tmp_path / ".env"
        _f.write_text("FT_A=from-file\n", encoding="utf-8")
        assert IEnviron.load_dotenv(_f) == 0
        assert os.environ["FT_A"] == "from-env"
