from __future__ import annotations

import json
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
SYSTEM_KEY: str = "system"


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


@lru_cache(maxsize=None)
def _load_inline_vault(
    setting_json: str,
    name: str,
    owner: str,
) -> Vault:
    # The JSON text is the cache key, a dict is not hashable
    _setting: SystemSetting = SystemSetting.from_dict(json.loads(setting_json))
    return Vault.load(
        system=_setting,
        name=name,
        owner=owner,
    )


def resolve_vault(
    payload: dict[str, Any],
    name: str,
) -> Vault:
    """
    The vault of the system setting found in the env `FORTRESS_SYSTEM_SETTING` (a YAML file),
    else in the payload key `system` (a dict), else fail.
    """
    _owner: str = os.environ.get(OWNER_ENV, DEFAULT_OWNER)
    _path: str | None = os.environ.get(SYSTEM_SETTING_ENV)
    if _path:
        return _load_vault(_path, name, _owner)
    _system: Any = payload.get(SYSTEM_KEY)
    if _system is None:
        raise ValueError(f"no system setting, set the env `{SYSTEM_SETTING_ENV}` or give `{SYSTEM_KEY}` in the payload")
    if not isinstance(_system, dict):
        raise ValueError(f"payload `{SYSTEM_KEY}` must be an object")
    return _load_inline_vault(json.dumps(_system, sort_keys=True), name, _owner)


def handler(
    payload: dict[str, Any] | None = None,
    context: Any | None = None,
) -> dict[str, Any]:
    """
    Run one dataset of a vault.
    The system setting is read from the file in the env `FORTRESS_SYSTEM_SETTING`,
    else from the payload key `system`, else the call fails.
    The runs are recorded under the owner in the env `FORTRESS_OWNER` (default `compute`),
    not under the node, and the interrupted runs of the owner are never failed here.

    Example:
    ----------
        payload = {
            "system": { ... },  # only when the env is not set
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

    _vault: Vault = resolve_vault(_payload, _names["vault"])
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
