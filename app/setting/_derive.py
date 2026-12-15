from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from app.internal.constant.assetfilesystem import AssetFilesystem
from app.internal.constant.storesystem import StoreSystem
from app.setting._log import LogSetting

# Per kind: the discriminator key,
# its local values (a path),
# its bucket values (a prefix)
_LAYOUT: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "vault": ("filesystem", (AssetFilesystem.LOCAL,), (AssetFilesystem.OSS, AssetFilesystem.S3)),
    "store": ("storesystem", (StoreSystem.FILE,), (StoreSystem.OSS, StoreSystem.S3)),
}


def _derive_location(
    kind: str,
    spec: Any,
    name: str,
) -> Any:
    # A name (reference) or an object is explicit already
    if not isinstance(spec, dict):
        return spec
    _key, _local, _bucket = _LAYOUT[kind]
    _out: dict[str, Any] = dict(spec)
    if _out.get("name") is None:
        _out["name"] = name
    _system = _out.get(_key)
    if _system in _local and _out.get("path") is None:
        _out["path"] = f"./local/{kind}/source/{name}"
    elif _system in _bucket and not _out.get("prefix"):
        _out["prefix"] = f"{kind}/source/{name}"
    return _out


def derive_source_locations(
    source: Any,
) -> Any:
    """
    Fill what a source's `vault` and `store` leave out, the same on every platform

    Every source keeps its data apart under `<kind>/source/<source name>`: a path under `./local`
    for a local vault or file store, a prefix in the bucket for OSS and S3. `name` defaults to the
    source name. The discriminator (`filesystem`, `storesystem`) and the bucket are never derived.
    """
    if not isinstance(source, dict) or not isinstance(source.get("name"), str):
        return source
    _out: dict[str, Any] = dict(source)
    for _kind in _LAYOUT:
        if _kind in _out:
            _out[_kind] = _derive_location(
                kind=_kind,
                spec=_out[_kind],
                name=source["name"],
            )
    return _out


def derive_source_log(
    system_log: LogSetting,
    name: str,
    timezone: str,
) -> LogSetting:
    """
    Log of a source, the system log under the source's own name, timezone and `source/<name>` folder

    Derived and never hand-written, so one rule finds the log of any source.
    """
    _path: str | None = None
    if system_log.file_path is not None:
        _path = str(PurePosixPath(system_log.file_path).parent / "source" / name)
    return LogSetting(
        name=name,
        level=system_log.level,
        timezone=timezone,
        metadata=system_log.metadata,
        console_verbose=system_log.console_verbose,
        console_format=system_log.console_format,
        file_path=_path,
        file_max_items=system_log.file_max_items,
    )
