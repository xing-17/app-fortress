from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.setting import (
    ABSSourceSetting,
    AliyunIdentitySetting,
    LocalIdentitySetting,
    LocalVaultSetting,
    OSSVaultSetting,
    SystemLogSetting,
    SystemSetting,
)

_VAULT = {"name": "main", "filesystem": "local", "path": "./vault"}
_FULL = {
    "identities": [
        {"name": "a", "platform": "local"},
        {"name": "b", "platform": "aliyun", "type": "ak", "access_key_id": "id"},
    ],
    "vaults": [
        {
            "name": "cloud",
            "filesystem": "oss",
            "bucket": "b",
            "region": "r",
            "identity": "b",
            "sources": [{"name": "src", "provider": "abs"}],
        },
        {
            "name": "local",
            "filesystem": "local",
            "path": "./vault",
            "sources": [{"name": "src", "provider": "abs"}, {"name": "rba", "provider": "rba"}],
        },
    ],
}


class TestSystemSetting:
    def test_defaults(self):
        _s = SystemSetting(vaults=[_VAULT])
        assert _s.name == "fortress"
        assert isinstance(_s.log, SystemLogSetting)
        assert _s.log.name == "system"
        assert _s.identities == []
        assert _s.computes == []

    def test_vaults_are_required(self):
        with pytest.raises(ValidationError):
            SystemSetting()
        with pytest.raises(ValidationError):
            SystemSetting(vaults=[])

    def test_none_for_defaulted_field_falls_back_to_default(self):
        _s = SystemSetting.from_dict({"vaults": [_VAULT], "name": None, "identities": None})
        assert _s.name == "fortress"
        assert _s.identities == []

    def test_lists_are_not_shared_between_instances(self):
        _a, _b = SystemSetting(vaults=[_VAULT]), SystemSetting(vaults=[_VAULT])
        _a.identities.append(LocalIdentitySetting(name="a"))
        assert _b.identities == []

    def test_from_dict_builds_nested_union_settings(self):
        _s = SystemSetting.from_dict(_FULL)
        assert isinstance(_s.identities[0], LocalIdentitySetting)
        assert isinstance(_s.identities[1], AliyunIdentitySetting)
        assert isinstance(_s.vaults[0], OSSVaultSetting)
        assert isinstance(_s.vaults[1], LocalVaultSetting)
        assert isinstance(_s.vaults[0].sources[0], ABSSourceSetting)

    def test_same_source_name_in_different_vaults(self):
        _s = SystemSetting.from_dict(_FULL)
        assert [_x.name for _x in _s.vaults[0].sources] == ["src"]
        assert [_x.name for _x in _s.vaults[1].sources] == ["src", "rba"]

    def test_system_has_no_top_level_sources(self):
        assert not hasattr(SystemSetting(vaults=[_VAULT]), "sources")

    def test_local_vault(self):
        assert isinstance(SystemSetting.from_dict({"vaults": [_VAULT]}).vaults[0], LocalVaultSetting)

    def test_multiple_vaults_keep_order(self):
        _s = SystemSetting.from_dict(_FULL)
        assert [_v.name for _v in _s.vaults] == ["cloud", "local"]

    def test_duplicate_vault_name_is_rejected(self):
        with pytest.raises(ValidationError, match="duplicate vault name: main"):
            SystemSetting.from_dict({"vaults": [_VAULT, {**_VAULT, "path": "./other"}]})

    def test_from_dict_rejects_invalid_vault(self):
        with pytest.raises(ValidationError):
            SystemSetting.from_dict({"vaults": [{"name": "v", "filesystem": "unknown"}]})

    def test_from_dict_rejects_mismatched_identity_platform(self):
        with pytest.raises(ValidationError):
            SystemSetting.from_dict({"vaults": [{**_VAULT, "identity": {"name": "i", "platform": "aliyun"}}]})

    def test_from_yaml(self, tmp_path):
        _f = tmp_path / "system.yaml"
        _f.write_text(
            "vaults:\n  - name: main\n    filesystem: local\n    path: ./vault\n",
            encoding="utf-8",
        )
        assert SystemSetting.from_yaml(_f).vaults[0].path == "./vault"

    def test_from_yaml_expands_env(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FT_NAME", "fort")
        _f = tmp_path / "system.yaml"
        _f.write_text(
            "name: x-${FT_NAME}\nvaults:\n  - name: main\n    filesystem: local\n    path: ./vault\n",
            encoding="utf-8",
        )
        assert SystemSetting.from_yaml(_f).name == "x-fort"

    def test_from_yaml_unset_env_names_variable(self, tmp_path, monkeypatch):
        monkeypatch.delenv("FT_MISSING", raising=False)
        _f = tmp_path / "system.yaml"
        _f.write_text("name: ${FT_MISSING}\n", encoding="utf-8")
        with pytest.raises(ValueError, match="system.yaml: environment variable FT_MISSING is not set"):
            SystemSetting.from_yaml(_f)

    def test_from_yaml_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            SystemSetting.from_yaml(tmp_path / "missing.yaml")

    def test_from_yaml_invalid_content(self, tmp_path):
        _f = tmp_path / "bad.yaml"
        _f.write_text("a: [unclosed\n", encoding="utf-8")
        with pytest.raises(ValueError, match="Failed to read YAML"):
            SystemSetting.from_yaml(_f)

    def test_export_round_trip(self):
        _s = SystemSetting.from_dict(_FULL)
        assert SystemSetting.from_dict(_s.export()).export() == _s.export()

    def test_describe_is_sorted_json(self):
        _text = SystemSetting(vaults=[_VAULT]).describe()
        assert _text.index('"log"') < _text.index('"name"') < _text.index('"vaults"')
