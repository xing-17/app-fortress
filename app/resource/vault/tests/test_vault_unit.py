from __future__ import annotations

import pytest

from app.internal.logstream import LogStream
from app.protocol.constant.constant import Tier
from app.protocol.run.run_status import RunStatus
from app.resource.identity.aws.identity import AWSIdentity
from app.resource.source.nswvg.source import NSWVGSource
from app.resource.source.nswvg.tests.conftest import dat, make_item, modern_b
from app.resource.vault import Vault
from app.setting import LocalVaultSetting, NSWVGSourceSetting, S3VaultSetting, SystemSetting
from app.setting._identity import AWSIdentitySetting


@pytest.fixture
def local_vault(tmp_path):
    return LocalVaultSetting(
        name="main",
        path=str(tmp_path / "lake"),
        sources=[NSWVGSourceSetting(name="nsw", provision_path=str(tmp_path / "provision"))],
    )


class TestFromSetting:
    def test_builds_the_storage_and_the_sources(self, local_vault):
        _vault = Vault.from_setting(local_vault, owner="node1")
        assert _vault.name == "main"
        assert list(_vault.sources) == ["nsw"]
        _source = _vault.source("nsw")
        assert isinstance(_source, NSWVGSource)
        assert _source.storage is _vault.storage
        assert _source.owner == "node1"

    def test_a_source_gets_its_own_log_cloned_from_the_root(self, local_vault):
        _vault = Vault.from_setting(local_vault, log_stream=LogStream(name="system"))
        assert _vault.source("nsw").log_stream.name == "nsw"

    def test_unknown_source_and_dataset_name_what_exists(self, local_vault):
        _vault = Vault.from_setting(local_vault)
        with pytest.raises(ValueError, match="Source 'x' not found in vault 'main', it has: nsw"):
            _vault.source("x")
        with pytest.raises(ValueError, match="Dataset 'x' not found"):
            _vault.dataset("nsw", "x")

    def test_export_has_no_storage(self, local_vault):
        assert Vault.from_setting(local_vault).export() == {"name": "main", "description": "", "sources": ["nsw"]}


class TestRunDataset:
    def test_runs_a_dataset_into_the_vault(self, local_vault, tmp_path):
        make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
        _vault = Vault.from_setting(local_vault, owner="node1")
        _record = _vault.run_dataset("nsw", "psi_week")
        assert _record.status == RunStatus.SUCCESS
        assert (_record.file_count, _record.row_count) == (1, 1)
        assert _vault.dataset("nsw", "psi_week").asset_read().read().height == 1


class TestCompactDataset:
    def test_compacts_the_origin_of_a_dataset(self, local_vault, tmp_path):
        make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
        _vault = Vault.from_setting(local_vault, owner="node1")
        _vault.run_dataset("nsw", "psi_week")
        _files = _vault.compact_dataset("nsw", "psi_week")
        assert (len(_files), sum(_f.rows for _f in _files)) == (1, 1)
        assert _vault.dataset("nsw", "psi_week").asset_read(Tier.COMPACT).read().height == 1


class TestLoad:
    def _system(self, vault, **kwargs):
        return SystemSetting(node="node7", vaults=[vault], **kwargs)

    def test_the_owner_is_the_node(self, local_vault):
        _vault = Vault.load(self._system(local_vault), "main")
        assert _vault.source("nsw").owner == "node7"

    def test_a_given_owner_wins_over_the_node(self, local_vault):
        _vault = Vault.load(self._system(local_vault), "main", owner="fc-1")
        assert _vault.source("nsw").owner == "fc-1"

    def test_unknown_vault_names_the_ones_of_the_system(self, local_vault):
        with pytest.raises(ValueError, match="Vault 'x' not found, the system has: main"):
            Vault.load(self._system(local_vault), "x")

    def test_a_named_identity_is_resolved_from_the_system(self):
        _s3 = S3VaultSetting(name="cloud", bucket="b", region="us-east-1", identity="prod")
        _identity = AWSIdentitySetting(name="prod", type="ak", access_key_id="a", secret_access_key="s")
        _vault = Vault.load(self._system(_s3, identities=[_identity]), "cloud")
        assert isinstance(_vault.storage.client.identity, AWSIdentity)
        assert _vault.storage.client.identity.name == "prod"

    def test_an_unknown_identity_name_is_reported(self):
        _s3 = S3VaultSetting(name="cloud", bucket="b", region="us-east-1", identity="prod")
        with pytest.raises(ValueError, match="identity 'prod' not found"):
            Vault.load(self._system(_s3), "cloud")
