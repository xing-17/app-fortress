from __future__ import annotations

import copy

import pytest

from app.setting._derive import derive_source_locations, derive_source_log
from app.setting._log import LogSetting
from app.setting._source import RBASourceSetting
from app.setting._vault import LocalVaultSetting
from app.setting.system import SystemSetting

_SYSTEM_LOG = {
    "name": "system",
    "level": "DEBUG",
    "timezone": "Australia/Sydney",
    "console_verbose": False,
    "console_format": "COLORTEXT",
    "file_path": "./local/.logs/system",
    "file_max_items": 500,
}


def _system(**source) -> SystemSetting:
    _source = {"name": "src", "provider": "rba", "timezone": "Asia/Shanghai", **source}
    return SystemSetting.from_dict({"log": _SYSTEM_LOG, "sources": [_source]})


class TestDeriveLocations:
    def test_local_vault_and_file_store_get_name_and_path(self):
        _s = _system(vault={"filesystem": "local"}, store={"storesystem": "file"}).sources[0]
        assert (_s.vault.name, _s.vault.path) == ("src", "./local/vault/source/src")
        assert (_s.store.name, _s.store.path) == ("src", "./local/store/source/src")

    @pytest.mark.parametrize("system", ["oss", "s3"])
    def test_bucket_vault_and_store_get_name_and_prefix(self, system):
        _s = _system(
            vault={"filesystem": system, "bucket": "b", "region": "r"},
            store={"storesystem": system, "bucket": "b", "region": "r"},
        ).sources[0]
        assert (_s.vault.name, _s.vault.prefix) == ("src", "vault/source/src")
        assert (_s.store.name, _s.store.prefix) == ("src", "store/source/src")

    def test_explicit_values_win(self):
        _s = _system(
            vault={"filesystem": "local", "name": "mine", "path": "./p"},
            store={"storesystem": "s3", "bucket": "b", "region": "r", "prefix": "x/y"},
        ).sources[0]
        assert (_s.vault.name, _s.vault.path) == ("mine", "./p")
        assert _s.store.prefix == "x/y"

    def test_reference_and_object_are_left_alone(self):
        _ref = derive_source_locations({"name": "src", "vault": "shared", "store": "shared"})
        assert (_ref["vault"], _ref["store"]) == ("shared", "shared")
        _obj = LocalVaultSetting(name="v", path="./v")
        assert derive_source_locations({"name": "src", "vault": _obj})["vault"] is _obj

    def test_discriminator_is_not_derived(self):
        with pytest.raises(ValueError):
            _system(vault={"bucket": "b"})

    def test_input_is_not_mutated(self):
        _raw = {"name": "src", "vault": {"filesystem": "local"}}
        _before = copy.deepcopy(_raw)
        derive_source_locations(_raw)
        assert _raw == _before

    def test_source_without_vault_stays_without(self):
        assert "vault" not in derive_source_locations({"name": "src", "provider": "rba"})


class TestDeriveLog:
    def test_source_log_is_the_system_log_under_the_source(self):
        _log = _system().sources[0].log
        assert _log.name == "src"
        assert _log.timezone == "Asia/Shanghai"
        assert _log.file_path == "local/.logs/source/src"
        assert (_log.level, _log.console_verbose, _log.console_format, _log.file_max_items) == (
            "DEBUG",
            False,
            "COLORTEXT",
            500,
        )

    def test_no_system_file_path_means_no_source_file_path(self):
        _s = SystemSetting.from_dict(
            {"log": {"name": "system"}, "sources": [{"name": "src", "provider": "rba"}]},
        )
        assert _s.log.file_path is None
        assert _s.sources[0].log.file_path is None

    def test_object_sources_get_the_log_too(self):
        _s = SystemSetting(sources=[RBASourceSetting(name="src")])
        assert _s.sources[0].log.name == "src"

    def test_hand_written_log_is_rejected(self):
        with pytest.raises(ValueError, match="log is derived from the system log"):
            _system(log={"name": "src", "level": "ERROR"})

    def test_export_round_trip_keeps_the_derived_log(self):
        _s = _system(vault={"filesystem": "local"})
        assert SystemSetting.from_dict(_s.export()).export() == _s.export()

    def test_derive_source_log_without_system_path(self):
        _log = derive_source_log(LogSetting(name="system"), "src", "UTC")
        assert (_log.name, _log.timezone, _log.file_path) == ("src", "UTC", None)
