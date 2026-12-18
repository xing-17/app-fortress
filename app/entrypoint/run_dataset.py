from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

from app.protocol.run.run import Run
from app.protocol.run.run_record import RunRecord
from app.resource.vault.vault import Vault
from app.setting.system import SystemSetting

SYSTEM_SETTING_ENV: str = "FORTRESS_SYSTEM_SETTING"
OWNER_ENV: str = "FORTRESS_OWNER"
DEFAULT_OWNER: str = "compute"
DEFAULT_SYSTEM_SETTING: str = "./system.yaml"


@lru_cache(maxsize=None)
def _load_vault(
    setting_path: str,
    name: str,
    owner: str,
) -> Vault:
    # A warm container reuses the vault
    # so its clients and sources are built once
    _setting: SystemSetting = SystemSetting.from_yaml(setting_path)
    return Vault.load(
        system=_setting,
        name=name,
        owner=owner,
    )


def handler(
    payload: dict[str, Any] | None = None,
    context: Any | None = None,
) -> dict[str, Any]:
    """
    Run one dataset of a vault, the system setting is read from the file in the env `FORTRESS_SYSTEM_SETTING`.
    The runs are recorded under the owner in the env `FORTRESS_OWNER` (default `compute`), not under the node,
    and the interrupted runs of the owner are never failed here.

    Example:
    ----------
        payload = {
            "vault": "<vault_name>",
            "source": "<source_name>",
            "dataset": "<dataset_name>",
            "params": { ... },
            "run_id": "<run_id of an earlier attempt, to redrive it>",
        }

    """
    _payload: dict[str, Any] = payload or {}
    _names: dict[str, str] = {}
    for _key in ("vault", "source", "dataset"):
        _value: Any = _payload.get(_key)
        if not isinstance(_value, str) or not _value:
            raise ValueError(f"payload needs `{_key}`")
        _names[_key] = _value

    _path: str = os.environ.get(SYSTEM_SETTING_ENV, DEFAULT_SYSTEM_SETTING)
    _owner: str = os.environ.get(OWNER_ENV, DEFAULT_OWNER)
    _vault: Vault = _load_vault(
        _path,
        _names["vault"],
        _owner,
    )
    _run_id: str | None = _payload.get("run_id")
    if _run_id:
        _run: Run | None = Run(run_id=_run_id)
    else:
        _run = None

    _record: RunRecord = _vault.run_dataset(
        source=_names["source"],
        dataset=_names["dataset"],
        params=_payload.get("params") or None,
        run=_run,
    )
    return {
        "ok": True,
        **_names,
        "run_id": _record.run_id,
        "status": _record.status.value,
        "file_count": _record.file_count,
        "row_count": _record.row_count,
    }
