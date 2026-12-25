from __future__ import annotations

import logging
from pathlib import Path

from fortress_app.machine import MachineMonitor
from fortress_app.setting import MachineSetting


class TestMachineMonitor:
    def test_snapshots_survive_a_restart_and_stay_bounded(
        self,
        tmp_path: Path,
    ):
        _setting: MachineSetting = MachineSetting(interval_seconds=3600, retention_hours=3)
        _path: Path = tmp_path / "machine.jsonl"
        _first: MachineMonitor = MachineMonitor(_setting, _path, logging.getLogger("test"))
        for _ in range(8):
            _first.record()
        assert len(_path.read_text().splitlines()) <= 2 * _setting.max_snapshots

        _second: MachineMonitor = MachineMonitor(_setting, _path, logging.getLogger("test"))
        _second.start()
        _second.stop()
        assert _second.snapshots() == _first.snapshots()
