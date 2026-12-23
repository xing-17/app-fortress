from __future__ import annotations

from collections.abc import Callable
from fnmatch import fnmatchcase
from typing import Any

from app.entrypoint import run_dataset
from app.resource.source._common._source import BaseSource

DATASETS_KEY: str = "datasets"
PARAMS_KEY: str = "params"
EXCLUDE_PREFIX: str = "!"
_PASSED_KEYS: tuple[str, ...] = (
    run_dataset.SYSTEM_KEY,
    "vault",
    "source",
    PARAMS_KEY,
    "full",
)


def select_datasets(
    source: BaseSource,
    spec: Any,
) -> list[str]:
    """
    The dataset names of a source that match `spec`, every dataset when it is None.
    `spec` is a comma separated string of patterns (`"psi_*, cpi_*"`) or a list of patterns,
    a pattern that matches nothing fails, so a typo is not a silent skip.
    A pattern that starts with `!` takes the datasets it matches out of the rest (`"delta_*, !delta_etf_*"`),
    and a spec of exclusions only starts from every dataset.
    """
    _all: list[str] = source.list_dataset_names()
    if spec is None:
        return _all
    if isinstance(spec, str):
        _items: list[Any] = spec.split(",")
    elif isinstance(spec, list):
        _items = spec
    else:
        _msg: str = f"payload `{DATASETS_KEY}` must be a string or a list of strings"
        raise ValueError(_msg)

    if not all(isinstance(_i, str) for _i in _items):
        _msg = f"payload `{DATASETS_KEY}` must be a string or a list of strings"
        raise ValueError(_msg)

    _patterns: list[str] = [_i.strip() for _i in _items if _i.strip()]
    if not _patterns:
        raise ValueError(f"payload `{DATASETS_KEY}` has no pattern")

    def _match(_pattern: str) -> list[str]:
        # A pattern that matches nothing is a typo, not a skip
        _hits: list[str] = [_n for _n in _all if fnmatchcase(_n, _pattern)]
        if not _hits:
            _msg = f"no dataset matches `{_pattern}`, options are: {', '.join(_all)}"
            raise ValueError(_msg)
        return _hits

    _includes: list[str] = [_p for _p in _patterns if not _p.startswith(EXCLUDE_PREFIX)]
    _excludes: list[str] = [_p[len(EXCLUDE_PREFIX) :].strip() for _p in _patterns if _p.startswith(EXCLUDE_PREFIX)]
    if not all(_excludes):
        raise ValueError(f"payload `{DATASETS_KEY}` has an empty exclusion")

    _selected: list[str] = []
    for _pattern in _includes:
        _selected.extend(_n for _n in _match(_pattern) if _n not in _selected)
    if not _includes:
        _selected = list(_all)
    _removed: set[str] = {_n for _pattern in _excludes for _n in _match(_pattern)}
    return [_n for _n in _selected if _n not in _removed]


def run_each(
    payload: dict[str, Any] | None,
    action: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """
    Run `action` for every selected dataset one after another, a failed dataset does not stop the others,
    and the call fails at the end when any failed so that the compute marks it failed.
    The `params` of the payload, an object, are given to the action of every dataset as they are.
    """
    _payload: dict[str, Any] = payload or {}
    if _payload.get(PARAMS_KEY) is not None and not isinstance(_payload[PARAMS_KEY], dict):
        raise ValueError(f"payload `{PARAMS_KEY}` must be an object")
    _names: dict[str, str] = {}
    for _key in ("vault", "source"):
        _value: Any = _payload.get(_key)
        if not isinstance(_value, str) or not _value:
            raise ValueError(f"payload needs `{_key}`")
        _names[_key] = _value

    _vault = run_dataset.resolve_vault(
        payload=_payload,
        name=_names["vault"],
    )
    _datasets: list[str] = select_datasets(
        source=_vault.source(_names["source"]),
        spec=_payload.get(DATASETS_KEY),
    )

    _base: dict[str, Any] = {}
    for _k in _PASSED_KEYS:
        if _k in _payload:
            _base[_k] = _payload[_k]

    _results: list[dict[str, Any]] = []
    for _dataset in _datasets:
        try:
            _results.append(action({**_base, "dataset": _dataset}))
        except Exception as e:
            _results.append(
                {
                    "ok": False,
                    "dataset": _dataset,
                    "error": f"{type(e).__name__}: {e}",
                }
            )

    _failed: list[dict[str, Any]] = []
    for _r in _results:
        if not _r["ok"]:
            _failed.append(_r)

    if _failed:
        _detail: str = "; ".join(f"{_r['dataset']}: {_r['error']}" for _r in _failed)
        _msg: str = f"{len(_failed)} of {len(_results)} datasets failed, {_detail}"
        raise RuntimeError(_msg)
    return {
        "ok": True,
        **_names,
        "dataset_count": len(_results),
        "results": _results,
    }
