from __future__ import annotations

import json

import pytest
import yaml

from app.entrypoint import run_dataset
from app.entrypoint.glue_job import dispatch, main
from app.entrypoint.run_dataset import SYSTEM_SETTING_ENV
from app.protocol.constant.constant import Tier
from app.resource.source.nswvg.tests.conftest import dat, make_item, modern_b

_NAMES = {"vault": "main", "source": "nsw", "dataset": "psi_week"}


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


class TestDispatch:
    def test_runs_the_dataset_by_default(self, system_yaml):
        _result = dispatch(dict(_NAMES))
        assert (_result["ok"], _result["status"], _result["file_count"]) == (True, "success", 1)

    def test_compacts_on_request(self, system_yaml):
        dispatch(dict(_NAMES))
        _result = dispatch({"action": "compact_dataset", **_NAMES})
        assert (_result["file_count"], _result["row_count"]) == (1, 1)
        _vault = run_dataset._load_vault(str(system_yaml), "main", "compute")
        assert _vault.dataset("nsw", "psi_week").asset_read(Tier.COMPACT).read_snapshot()

    def test_unknown_action_is_rejected(self):
        with pytest.raises(ValueError, match="unknown action"):
            dispatch({"action": "drop_everything"})

    def test_the_payload_is_not_modified(self, system_yaml):
        _payload = {"action": "run_dataset", **_NAMES}
        dispatch(_payload)
        assert _payload["action"] == "run_dataset"


class TestMain:
    def test_reads_the_payload_argument_and_ignores_other_glue_arguments(self, system_yaml, capsys):
        _argv = ["--JOB_NAME", "j", "--payload", json.dumps(_NAMES), "--JOB_RUN_ID", "jr_1"]
        _result = main(_argv)
        assert _result["ok"] is True
        assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["run_id"] == _result["run_id"]

    def test_a_failure_propagates_so_that_glue_fails_the_run(self, system_yaml):
        with pytest.raises(ValueError, match="needs `dataset`"):
            main(["--payload", json.dumps({"vault": "main", "source": "nsw"})])

    def test_payload_must_be_an_object(self):
        with pytest.raises(ValueError, match="JSON object"):
            main(["--payload", "[1]"])
