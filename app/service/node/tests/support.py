from __future__ import annotations

from pathlib import Path

import polars as pl

from app.internal.logstream import LogStream
from app.protocol.run.run import Run
from app.protocol.run.run_record import RunRecord
from app.resource._client.local.client import LocalObjectClient
from app.resource.source._common.tests.fakes.base import FakeSource
from app.resource.vault import Vault
from app.resource.vault.object_storage import ObjectStorage
from app.setting import LocalVaultSetting


def build_vault(
    root: Path,
    name: str = "v",
    source: str = "src",
    owner: str = "centre",
    max_threads: int = 1,
) -> Vault:
    """A local vault under `root` with one fake source (datasets alpha and beta), the way the node tests use it."""
    _path: Path = root / name
    _storage: ObjectStorage = ObjectStorage(LocalObjectClient(_path))
    _source: FakeSource = FakeSource(
        name=source,
        max_threads=max_threads,
        log_stream=LogStream(name=source, console_verbose=False),
        storage=_storage,
        owner=owner,
    )
    return Vault(
        name=name,
        storage=_storage,
        sources={source: _source},
        setting=LocalVaultSetting(name=name, path=str(_path)),
    )


def write_dataset(
    vault: Vault,
    source: str,
    dataset: str,
    df: pl.DataFrame,
    run: Run | None = None,
) -> RunRecord:
    """Write `df` into a dataset as one finished run, the data file of a partition is `<run_id>.parquet`."""
    _dataset = vault.dataset(source, dataset)
    _writer = _dataset.asset_write()
    _run: Run = run or Run.new()
    _writer.start_run(_run, _dataset.owner, _dataset.write_mode)
    _healths = _writer.write(df, _run, _dataset.write_mode)
    return _writer.finish_run(_run, _healths)
