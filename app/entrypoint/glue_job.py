from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from typing import Any

from app.entrypoint import compact_dataset, run_dataset

ACTION_KEY: str = "action"
DEFAULT_ACTION: str = "run_dataset"

_ACTIONS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "run_dataset": run_dataset.handler,
    "compact_dataset": compact_dataset.handler,
}


def dispatch(
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Run the action named in the payload (`run_dataset` by default), the rest of the payload goes to its handler.

    Example:
    ----------
        payload = {"action": "compact_dataset", "vault": "<vault>", "source": "<source>", "dataset": "<dataset>"}

    """
    _payload: dict[str, Any] = dict(payload or {})
    _action: Any = _payload.pop(ACTION_KEY, DEFAULT_ACTION)
    _handler: Callable[[dict[str, Any]], dict[str, Any]] | None = _ACTIONS.get(_action)
    if _handler is None:
        raise ValueError(f"unknown action {_action!r}, expecting one of {sorted(_ACTIONS)}")
    return _handler(_payload)


def main(
    argv: list[str] | None = None,
) -> dict[str, Any]:
    """
    Script of a Glue job, the payload is the JSON job argument `--payload`, the other Glue arguments are ignored.
    A failure propagates so that Glue marks the job run as FAILED.
    """
    _parser: argparse.ArgumentParser = argparse.ArgumentParser()
    _parser.add_argument("--payload", default="{}")
    _args, _ = _parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    _payload: Any = json.loads(_args.payload)
    if not isinstance(_payload, dict):
        raise ValueError("--payload must be a JSON object")
    _result: dict[str, Any] = dispatch(_payload)
    print(json.dumps(_result, ensure_ascii=False))
    return _result


if __name__ == "__main__":
    main()
