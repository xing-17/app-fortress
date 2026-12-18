from __future__ import annotations

import pytest
import yaml

from app.entrypoint import run_dataset
from app.entrypoint.run_dataset import SYSTEM_SETTING_ENV
from app.resource.source.nswvg.tests.conftest import dat, make_item, modern_b


@pytest.fixture(autouse=True)
def _fresh_vault_cache():
    run_dataset._load_vault.cache_clear()
    run_dataset._load_inline_vault.cache_clear()
    yield
    run_dataset._load_vault.cache_clear()
    run_dataset._load_inline_vault.cache_clear()


@pytest.fixture
def system_yaml(tmp_path, monkeypatch):
    # One vault `main` with the source `nsw` (datasets psi_week, psi_year), only psi_week has provision data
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
