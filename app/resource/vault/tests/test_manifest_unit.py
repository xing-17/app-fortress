from __future__ import annotations

import json

import pytest

from app.protocol.run.run import Run
from app.protocol.run.run_status import RunStatus
from app.resource.source.nswvg.tests.conftest import dat, make_item, modern_b
from app.resource.vault import Vault
from app.resource.vault.manifest import MANIFEST_LOCATION, build_manifest, vault_root, write_manifest
from app.setting import LocalVaultSetting, NSWVGSourceSetting, OSSVaultSetting, S3VaultSetting


@pytest.fixture
def setting(tmp_path):
    return LocalVaultSetting(
        name="main",
        path=str(tmp_path / "lake"),
        sources=[NSWVGSourceSetting(name="nsw", provision_path=str(tmp_path / "provision"))],
    )


@pytest.fixture
def vault(setting):
    return Vault.from_setting(setting, owner="node1")


def _row_of(rows, dataset):
    return next(_r for _r in rows if _r["dataset"] == dataset)


class TestVaultRoot:
    def test_local_is_the_resolved_directory(self, setting, tmp_path):
        assert vault_root(setting) == (tmp_path / "lake").resolve().as_posix()

    @pytest.mark.parametrize("klass", [S3VaultSetting, OSSVaultSetting])
    def test_a_bucket_is_an_s3_url_with_its_prefix(self, klass):
        assert vault_root(klass(name="c", bucket="b", region="r", prefix="/fortress/")) == "s3://b/fortress"
        assert vault_root(klass(name="c", bucket="b", region="r")) == "s3://b"


class TestBuildManifest:
    def test_one_row_per_dataset_with_the_declaration(self, vault, setting):
        _rows = build_manifest(vault)
        _names = sorted(_r["dataset"] for _r in _rows)
        assert _names == sorted(vault.source("nsw").list_dataset_names())
        _row = _row_of(_rows, "psi_week")
        assert _row["vault"] == "main"
        assert _row["source"] == "nsw"
        assert _row["root"] == vault_root(setting)
        assert _row["write_mode"] == "overwrite"
        assert _row["partitions"] == "date"
        assert _row["tiers"] == "origin"

    def test_a_dataset_that_never_ran_has_empty_state(self, vault):
        _row = _row_of(build_manifest(vault), "psi_week")
        assert _row["definition_hash8"] == ""
        assert _row["last_run_id"] == ""
        assert _row["last_success_at"] == ""
        assert _row["error"] == ""

    def test_state_of_the_newest_success(self, vault, tmp_path):
        make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
        _record = vault.run_dataset("nsw", "psi_week")
        assert _record.status == RunStatus.SUCCESS

        _row = _row_of(build_manifest(vault), "psi_week")
        assert _row["last_run_id"] == _record.run_id
        assert _row["last_success_at"].endswith("Z")
        assert (_row["last_success_rows"], _row["last_success_files"]) == (1, 1)
        assert _row["definition_run_id"] == _record.run_id
        assert len(_row["definition_hash8"]) == 8

    def test_the_compact_tier_is_listed_once_it_has_a_snapshot(self, vault, tmp_path):
        make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
        vault.run_dataset("nsw", "psi_week")
        _row = _row_of(build_manifest(vault), "psi_week")
        assert (_row["tiers"], _row["compact_run_id"]) == ("origin", "")

        _files = vault.compact_dataset("nsw", "psi_week")
        _row = _row_of(build_manifest(vault), "psi_week")
        assert (_row["tiers"], _row["compact_run_id"]) == ("origin,compact", _files[0].run_id)

    def test_a_later_failure_does_not_hide_the_last_success(self, vault, tmp_path):
        make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
        _ok = vault.run_dataset("nsw", "psi_week")
        _dataset = vault.dataset("nsw", "psi_week")
        _writer = _dataset.asset_write()
        _failed = Run.new()
        _writer.start_run(_failed, "node1", _dataset.write_mode)
        _writer.fail_run(_failed, "boom", [])

        _row = _row_of(build_manifest(vault), "psi_week")
        assert _row["last_success_at"] != ""
        assert _row["last_run_id"] == max(_ok.run_id, _failed.run_id)

    def test_a_vault_without_a_setting_is_refused(self, vault):
        vault.setting = None
        with pytest.raises(ValueError, match="without a setting"):
            build_manifest(vault)

    def test_an_unreadable_dataset_keeps_its_row_with_the_reason(self, vault, monkeypatch):
        _dataset = vault.dataset("nsw", "psi_week")

        def _boom():
            raise OSError("storage down")

        monkeypatch.setattr(type(_dataset), "asset_read", lambda self, tier=None: _boom())
        _row = _row_of(build_manifest(vault), "psi_week")
        assert _row["error"] == "OSError: storage down"
        assert _row["last_run_id"] == ""


class TestWriteManifest:
    def test_puts_a_flat_json_array_at_the_root(self, vault, setting, tmp_path):
        _rows = write_manifest(vault)
        _stored = json.loads((tmp_path / "lake" / MANIFEST_LOCATION).read_text(encoding="utf-8"))
        assert _stored == _rows
        assert all(not isinstance(_v, (dict, list)) for _r in _stored for _v in _r.values())

    def test_a_second_write_replaces_the_first(self, vault, tmp_path):
        write_manifest(vault)
        make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
        vault.run_dataset("nsw", "psi_week")
        write_manifest(vault)
        _stored = json.loads((tmp_path / "lake" / MANIFEST_LOCATION).read_text(encoding="utf-8"))
        assert _row_of(_stored, "psi_week")["last_success_rows"] == 1
