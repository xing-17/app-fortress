from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.protocol._common.protocol_json import dump_rows, to_iso
from app.protocol.asset.asset_definition_history import AssetDefinitionHistory
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.asset.asset_read import AssetRead
from app.protocol.constant.constant import Kind, Tier
from app.protocol.run.run import Run
from app.protocol.run.run_file import RunFile
from app.protocol.run.run_record import RunRecord
from app.protocol.run.run_status import RunStatus
from app.protocol.storage.storage import Storage
from app.resource.source._common._dataset import BaseDataset
from app.resource.vault.vault import Vault
from app.setting._vault import AbstractVaultSetting, LocalVaultSetting, OSSVaultSetting, S3VaultSetting

MANIFEST_LOCATION: str = "manifest.json"


def vault_root(setting: AbstractVaultSetting) -> str:
    """
    Where a query engine finds the vault: the directory of a local vault, `s3://bucket/prefix` of a bucket.

    An OSS bucket is named with the `s3` scheme too, DuckDB reads it through the S3 compatible endpoint.
    """
    if isinstance(setting, LocalVaultSetting):
        return Path(setting.path).expanduser().resolve().as_posix()
    if isinstance(setting, (S3VaultSetting, OSSVaultSetting)):
        _prefix: str = setting.prefix.strip("/")
        return f"s3://{setting.bucket}/{_prefix}" if _prefix else f"s3://{setting.bucket}"
    _msg: str = f"Vault '{setting.name}': no root for filesystem '{setting.filesystem}'"
    raise NotImplementedError(_msg)


def build_manifest(
    vault: Vault,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """
    The rows of the manifest of a vault, one row per dataset of its sources, sources in name order.

    The manifest is a cache of what the paths already say, it is never the truth and can be rebuilt any time.
    A dataset whose files cannot be read still gets a row, with the reason in `error` and the rest empty.

    Columns:
    ----------
        vault, source, dataset, root, write_mode, partitions ("year,month"), frequency, tiers ("origin", or
        "origin,compact" once a compact snapshot exists), compact_run_id (the newest run that wrote a file of
        the compact tier, "" without one, the files are `compact/partitions/<run_id>-*.parquet`),
        definition_run_id and definition_hash8 of the newest definition, last_run_id, last_success_at,
        last_success_rows and last_success_files of the newest run that succeeded, error, generated_at.
    """
    if vault.setting is None:
        _msg: str = f"Vault '{vault.name}' was built without a setting, it has no root to put in the manifest"
        raise ValueError(_msg)

    _root: str = vault_root(vault.setting)
    _generated_at: str = to_iso(now or datetime.now(timezone.utc))
    _rows: list[dict[str, Any]] = []
    for _source_name in sorted(vault.sources):
        _source = vault.sources[_source_name]
        for _dataset in sorted(_source.list_datasets(), key=lambda _d: _d.name):
            _row: dict[str, Any] = {
                "vault": vault.name,
                "source": _source_name,
                "dataset": _dataset.name,
                "root": _root,
                "write_mode": str(_dataset.write_mode),
                "partitions": ",".join(_dataset.partitions),
                "frequency": str(_dataset.frequency),
                "tiers": "origin",
                "compact_run_id": "",
                "definition_run_id": "",
                "definition_hash8": "",
                "last_run_id": "",
                "last_success_at": "",
                "last_success_rows": 0,
                "last_success_files": 0,
                "error": "",
                "generated_at": _generated_at,
            }
            try:
                _row.update(_dataset_state(vault, _dataset))
            except Exception as e:
                _row["error"] = f"{type(e).__name__}: {e}"[:500]
            _rows.append(_row)
    return _rows


def write_manifest(
    vault: Vault,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build the manifest of a vault and put it at the vault root, returns its rows."""
    _rows: list[dict[str, Any]] = build_manifest(vault, now)
    vault.storage.put(MANIFEST_LOCATION, dump_rows(_rows, indent=2))
    return _rows


def _dataset_state(
    vault: Vault,
    dataset: BaseDataset,
) -> dict[str, Any]:
    _layout: AssetLayout = AssetLayout(source=dataset.source, dataset=dataset.name)
    _state: dict[str, Any] = {}

    _snapshot: list[RunFile] = dataset.asset_read(Tier.COMPACT).read_snapshot()
    if _snapshot:
        _state["tiers"] = "origin,compact"
        _state["compact_run_id"] = max(_f.run_id for _f in _snapshot)

    _versions: list[tuple[str, str]] = AssetDefinitionHistory(vault.storage, _layout).versions()
    if _versions:
        _state["definition_run_id"], _state["definition_hash8"] = _versions[-1]

    _read: AssetRead = dataset.asset_read()
    _latest: RunRecord | None = None
    _success: RunRecord | None = None
    for _day in run_days(vault.storage, _layout):
        _records: list[RunRecord] = _read.list_runs([_day])
        if _records and _latest is None:
            _latest = _records[-1]
        _success = next((_r for _r in reversed(_records) if _r.status == RunStatus.SUCCESS), None)
        if _success is not None:
            break

    if _latest is not None:
        _state["last_run_id"] = _latest.run_id
    if _success is not None:
        _state["last_success_at"] = to_iso(_success.finished_at)
        _state["last_success_rows"] = _success.row_count
        _state["last_success_files"] = _success.file_count
    return _state


# Days that hold a run of the dataset, newest first, from the listing of the runs folder alone
def run_days(
    storage: Storage,
    layout: AssetLayout,
) -> list[str]:
    _days: set[str] = set()
    for _o in storage.list_objects(layout.kind_path(Kind.RUNS)):
        try:
            _days.add(Run(run_id=AssetLayoutParse.parse(_o.location).run_id).day)
        except ValueError:
            continue
    return sorted(_days, reverse=True)
