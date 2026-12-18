from __future__ import annotations

import pytest
import yaml

from app.entrypoint import run_dataset
from app.entrypoint.run_dataset import SYSTEM_SETTING_ENV, handler
from app.internal.constant.computestatus import ComputeStatus
from app.protocol.run.run import Run
from app.protocol.run.run_status import RunStatus
from app.resource.compute.pyentrypoint.compute import PyEntrypointCompute

_PAYLOAD = {"vault": "main", "source": "nsw", "dataset": "psi_week"}


class TestHandler:
    def test_runs_the_dataset_of_the_vault(self, system_yaml):
        _result = handler(_PAYLOAD)
        assert _result["ok"] is True
        assert (_result["status"], _result["file_count"], _result["row_count"]) == ("success", 1, 1)
        assert _result["run_id"]

    def test_the_vault_is_built_once_per_process(self, system_yaml):
        handler(_PAYLOAD)
        handler(_PAYLOAD)
        assert run_dataset._load_vault.cache_info().misses == 1

    def test_a_run_id_redrives_the_run(self, system_yaml):
        _first = handler(_PAYLOAD)
        assert handler({**_PAYLOAD, "run_id": _first["run_id"]})["run_id"] == _first["run_id"]

    @pytest.mark.parametrize("missing", ["vault", "source", "dataset"])
    def test_names_are_required(self, system_yaml, missing):
        with pytest.raises(ValueError, match=f"`{missing}`"):
            handler({k: v for k, v in _PAYLOAD.items() if k != missing})

    def test_unknown_vault_fails(self, system_yaml):
        with pytest.raises(ValueError, match="Vault 'x' not found"):
            handler({**_PAYLOAD, "vault": "x"})

    def test_the_system_comes_from_the_payload_without_the_env(self, system_yaml, monkeypatch):
        _system = yaml.safe_load(system_yaml.read_text())
        monkeypatch.delenv(SYSTEM_SETTING_ENV)
        assert handler({**_PAYLOAD, "system": _system})["status"] == "success"
        handler({**_PAYLOAD, "system": _system})
        assert run_dataset._load_inline_vault.cache_info().misses == 1

    def test_the_env_wins_over_the_payload(self, system_yaml):
        assert handler({**_PAYLOAD, "system": {}})["status"] == "success"

    def test_no_system_setting_fails(self, system_yaml, monkeypatch):
        monkeypatch.delenv(SYSTEM_SETTING_ENV)
        with pytest.raises(ValueError, match="no system setting"):
            handler(_PAYLOAD)

    def test_the_payload_system_must_be_an_object(self, system_yaml, monkeypatch):
        monkeypatch.delenv(SYSTEM_SETTING_ENV)
        with pytest.raises(ValueError, match="must be an object"):
            handler({**_PAYLOAD, "system": "x.yaml"})


class TestOwner:
    def _owner_of(self, system_yaml, run_id, owner):
        _vault = run_dataset._load_vault(str(system_yaml), "main", owner)
        return _vault.dataset("nsw", "psi_week").asset_read().read_run(run_id).owner

    def test_runs_are_recorded_under_the_compute_label_not_the_node(self, system_yaml):
        _result = handler(_PAYLOAD)
        assert self._owner_of(system_yaml, _result["run_id"], "compute") == "compute"

    def test_the_owner_comes_from_the_environment(self, system_yaml, monkeypatch):
        monkeypatch.setenv(run_dataset.OWNER_ENV, "fc-prod")
        _result = handler(_PAYLOAD)
        assert self._owner_of(system_yaml, _result["run_id"], "fc-prod") == "fc-prod"

    def test_a_running_record_of_the_owner_survives_another_run(self, system_yaml):
        _vault = run_dataset._load_vault(str(system_yaml), "main", "compute")
        _dataset = _vault.dataset("nsw", "psi_week")
        _live = Run.new()
        _dataset.asset_write().start_run(_live, "compute", _dataset.write_mode)
        handler(_PAYLOAD)
        assert _dataset.asset_read().read_run(_live.run_id).status == RunStatus.RUNNING


class TestOnCompute:
    def test_a_compute_runs_the_entrypoint(self, system_yaml):
        _compute = PyEntrypointCompute(name="local_run", entrypoint="app.entrypoint.run_dataset:handler")
        _run = _compute.execute(_PAYLOAD)
        assert _run.status == ComputeStatus.COMPLETED
        assert _run.result["status"] == "success"
