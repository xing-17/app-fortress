from __future__ import annotations

from typing import Any

from app.entrypoint import run_dataset
from app.entrypoint._run_each import run_each


def handler(
    payload: dict[str, Any] | None = None,
    context: Any | None = None,
) -> dict[str, Any]:
    """
    Run several datasets of a source one after another, every dataset of the source when `datasets` is not given.
    The setting is found like in `run_dataset.handler`, `params` and `run_id` are not supported here.

    Example:
    ----------
        payload = {
            "system": { ... },  # only when the env is not set
            "vault": "<vault_name>",
            "source": "<source_name>",
            "datasets": "psi_*, cpi_*",  # patterns, optional
        }

    """
    return run_each(
        payload,
        run_dataset.handler,
    )
