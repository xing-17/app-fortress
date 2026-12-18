from __future__ import annotations

import pytest
import yaml

from app.entrypoint import run_dataset
from app.entrypoint.compact_dataset import handler
from app.entrypoint.run_dataset import SYSTEM_SETTING_ENV
from app.entrypoint.run_dataset import handler as run_handler
from app.protocol.constant.constant import Tier
from app.resource.source.nswvg.tests.conftest import dat, make_item, modern_b


@pytest.fixture(autouse=True)
def _fresh_vault_cache():
    run_dataset._load_vault.cache_clear()
    yield
    run_dataset._load_vault.cache_clear()


@pytest.fixture
def system_yaml(tmp_path, monkeypatch):
    _path = tmp_path / "system.yaml"
    _path.write_text(
        yaml.safe_dump(
            {
                "node": "node1",
                "vaults": [
                    {
                        "name": "main",
                        "filesystem": "local",
                        "path": str(tmp_path / "lake"),
                        "sources": [
                            {"name": "nsw", "provider": "nswvg", "provision_path": str(tmp_path / "provision")}
                        ],
                    }
                ],
            }
        )
    )
    make_item(tmp_path / "provision" / "psi_week", "20260105", {"a.DAT": dat(modern_b())})
    monkeypatch.setenv(SYSTEM_SETTING_ENV, str(_path))
    return _path


_PAYLOAD = {"vault": "main", "source": "nsw", "dataset": "psi_week"}


class TestHandler:
    def test_compacts_what_a_run_wrote(self, system_yaml):
        run_handler(_PAYLOAD)
        _result = handler(_PAYLOAD)
        assert _result["ok"] is True
        assert (_result["file_count"], _result["row_count"]) == (1, 1)

        _vault = run_dataset._load_vault(str(system_yaml), "main", "compute")
        _snapshot = _vault.dataset("nsw", "psi_week").asset_read(Tier.COMPACT).read_snapshot()
        assert _snapshot[0].run_id == _result["run_id"]

    def test_a_dataset_without_data_compacts_nothing(self, system_yaml):
        _result = handler(_PAYLOAD)
        assert (_result["run_id"], _result["file_count"], _result["row_count"]) == ("", 0, 0)

    @pytest.mark.parametrize("missing", ["vault", "source", "dataset"])
    def test_names_are_required(self, system_yaml, missing):
        with pytest.raises(ValueError, match=f"`{missing}`"):
            handler({k: v for k, v in _PAYLOAD.items() if k != missing})
