from __future__ import annotations

import os
from typing import Any

from app.entrypoint.run_dataset import (
    DEFAULT_OWNER,
    DEFAULT_SYSTEM_SETTING,
    OWNER_ENV,
    SYSTEM_SETTING_ENV,
    _load_vault,
)
from app.protocol.run.run_file import RunFile
from app.resource.vault.vault import Vault


def handler(
    payload: dict[str, Any] | None = None,
    context: Any | None = None,
) -> dict[str, Any]:
    """
    Rebuild the compact tier of one dataset of a vault, it reads the origin tier and changes nothing there, so
    it can be repeated or retried any time. The setting is found like in `run_dataset.handler`.

    Example:
    ----------
        payload = {
            "vault": "<vault_name>",
            "source": "<source_name>",
            "dataset": "<dataset_name>",
        }

    """
    _payload: dict[str, Any] = payload or {}
    _names: dict[str, str] = {}
    for _key in ("vault", "source", "dataset"):
        _value: Any = _payload.get(_key)
        if not isinstance(_value, str) or not _value:
            raise ValueError(f"payload needs `{_key}`")
        _names[_key] = _value

    _vault: Vault = _load_vault(
        os.environ.get(SYSTEM_SETTING_ENV, DEFAULT_SYSTEM_SETTING),
        _names["vault"],
        os.environ.get(OWNER_ENV, DEFAULT_OWNER),
    )
    _files: list[RunFile] = _vault.compact_dataset(
        source=_names["source"],
        dataset=_names["dataset"],
    )
    return {
        "ok": True,
        **_names,
        "run_id": _files[0].run_id if _files else "",
        "file_count": len(_files),
        "row_count": sum(_f.rows for _f in _files),
    }
