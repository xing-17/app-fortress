from __future__ import annotations

from typing import Any

from app.entrypoint import compact_dataset
from app.entrypoint._run_each import run_each


def handler(
    payload: dict[str, Any] | None = None,
    context: Any | None = None,
) -> dict[str, Any]:
    """
    Rebuild the compact tier of several datasets of a source one after another,
    every dataset of the source when `datasets` is not given.
    The payload is the one of `run_datasets.handler`; a compaction takes no `params`, so they are ignored,
    and an optional `full` (true packs every origin file again) goes to every dataset.

    Example:
    ----------
        payload = {
            "system": { ... },  # only when the env is not set
            "vault": "<vault_name>",
            "source": "<source_name>",
            "datasets": "psi_*, cpi_*",  # patterns, optional
        }

    Returns:
    --------
        dict[str, Any]: A dictionary containing the result of the compaction for each dataset, including keys:
            - "ok": True if the operation succeeded.
            - "vault": The name of the vault.
            - "source": The name of the source.
            - "dataset": The name of the dataset.
            - "run_id": The run ID of the compaction.
            - "file_count": The number of files processed.
            - "row_count": The total number of rows processed.

    """
    return run_each(
        payload,
        compact_dataset.handler,
    )
