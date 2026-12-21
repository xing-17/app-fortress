"""Backfill the `delta_*` datasets of the tushare source into the local fnt vault, one day per run."""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta

from app.entrypoint.run_dataset import resolve_vault
from app.internal.util.environ import IEnviron

START: date = date(2026, 12, 18)
END: date = date(2026, 12, 18)

IEnviron.load_dotenv("settings/.env")
os.environ["FORTRESS_SYSTEM_SETTING"] = "settings/system.yaml"

_vault = resolve_vault({}, "fnt_local")
# full_* datasets are snapshots with no date window, so only delta_* is backfilled
_datasets: list[str] = [_n for _n in _vault.source("tushare").list_dataset_names() if _n.startswith("delta_")]

_failed: list[str] = []
_day: date = START
while _day <= END:
    for _name in _datasets:
        _key: str = _day.strftime("%Y%m%d")
        try:
            _record = _vault.run_dataset("tushare", _name, params={"start_date": _key, "end_date": _key})
            print(f"{_key} {_name:<34} {_record.status.value:<8} files={_record.file_count} rows={_record.row_count}")
        except Exception as e:
            _failed.append(f"{_key} {_name}: {type(e).__name__}: {e}")
    _day += timedelta(days=1)

print(f"\n{len(_failed)} failed")
for _line in _failed:
    print(_line)
sys.exit(1 if _failed else 0)
