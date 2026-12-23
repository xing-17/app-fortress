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
    Compact what changed in the origin tier of one dataset of a vault,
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
            "full": False,  # optional, True packs every origin file again
        }

    Returns:
    --------
        dict[str, Any]: A dictionary containing the result of the compaction, including keys:
            - "ok": True if the operation succeeded.
            - "vault": The name of the vault.
            - "source": The name of the source.
            - "dataset": The name of the dataset.
            - "run_id": The newest run that wrote a file of the compact tier.
            - "file_count": The number of files of the compact tier.
            - "row_count": The total number of rows of the compact tier.

    """
    _payload: dict[str, Any] = payload or {}
    _names: dict[str, str] = {}
    for _key in ("vault", "source", "dataset"):
        _value: Any = _payload.get(_key)
        if not isinstance(_value, str) or not _value:
            raise ValueError(f"payload needs `{_key}`")
        _names[_key] = _value
    _full: Any = _payload.get("full", False)
    if not isinstance(_full, bool):
        raise ValueError("payload `full` must be true or false")

    _vault: Vault = resolve_vault(_payload, _names["vault"])
    _files: list[RunFile] = _vault.compact_dataset(
        source=_names["source"],
        dataset=_names["dataset"],
        full=_full,
    )
    return {
        "ok": True,
        **_names,
        "run_id": max((_f.run_id for _f in _files), default=""),
        "file_count": len(_files),
        "row_count": sum(_f.rows for _f in _files),
    }
