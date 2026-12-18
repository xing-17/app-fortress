from __future__ import annotations

from typing import Any

from app.entrypoint.run_dataset import resolve_vault
from app.protocol.run.run_file import RunFile
from app.resource.vault.vault import Vault


def handler(
    payload: dict[str, Any] | None = None,
    context: Any | None = None,
) -> dict[str, Any]:
    """
    Rebuild the compact tier of one dataset of a vault,
    it reads the origin tier and changes nothing there,
    so it can be repeated or retried any time.
    The setting is found like in `run_dataset.handler`.

    Example:
    ----------
        payload = {
            "system": { ... },  # only when the env is not set
            "vault": "<vault_name>",
            "source": "<source_name>",
            "dataset": "<dataset_name>",
        }

    Returns:
    --------
        dict[str, Any]: A dictionary containing the result of the compaction, including keys:
            - "ok": True if the operation succeeded.
            - "vault": The name of the vault.
            - "source": The name of the source.
            - "dataset": The name of the dataset.
            - "run_id": The run ID of the compaction.
            - "file_count": The number of files processed.
            - "row_count": The total number of rows processed.

    """
    _payload: dict[str, Any] = payload or {}
    _names: dict[str, str] = {}
    for _key in ("vault", "source", "dataset"):
        _value: Any = _payload.get(_key)
        if not isinstance(_value, str) or not _value:
            raise ValueError(f"payload needs `{_key}`")
        _names[_key] = _value

    _vault: Vault = resolve_vault(_payload, _names["vault"])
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
