from __future__ import annotations

import ctypes
import ctypes.util
import json
import logging
import sys
import threading
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import Any, ClassVar

import psutil

from fortress_app.machine.snapshot import MachineSnapshot
from fortress_app.setting import MachineSetting


class MachineMonitor:
    """
    Records the state of the host machine and keeps it on disk, so a restart can still look back.

    Args:
    ----------
        setting (MachineSetting):
            Interval and retention.
        path (Path):
            JSON lines file the snapshots are kept in.
        logger (logging.Logger):
            Where failed readings are reported.

    Methods:
    ----------
        start() -> None:
            Load the kept snapshots and record one every interval.
        stop() -> None:
            Stop recording.
        sample() -> MachineSnapshot:
            Read the machine now, not recorded.
        record() -> None:
            Read the machine now and keep it.
        snapshots(hours: float | None = None) -> list[dict]:
            Kept snapshots oldest first, all or those of the last `hours`.

    """

    # ---------- Class variables ----------
    # CPU percent is measured since the previous call, give the first reading a window
    _warmup_seconds: ClassVar[float] = 1.0
    _mb: ClassVar[int] = 1024**2

    # ---------- Instance variables ----------
    setting: MachineSetting
    path: Path
    logger: logging.Logger
    _snapshots: deque[MachineSnapshot]
    _lock: threading.Lock
    _stop_event: threading.Event
    _worker: threading.Thread | None
    _process: psutil.Process | None
    _appended: int

    def __init__(
        self,
        setting: MachineSetting,
        path: Path,
        logger: logging.Logger,
    ) -> None:
        self.setting = setting
        self.path = Path(path)
        self.logger = logger
        self._snapshots = deque(maxlen=setting.max_snapshots)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker = None
        self._process = None
        self._appended = 0

    # ---------- Public methods ----------
    def start(self) -> None:
        self._load()
        self._process = psutil.Process()
        psutil.cpu_percent(interval=None)
        self._process.cpu_percent(interval=None)
        self._stop_event = threading.Event()
        self._worker = threading.Thread(
            target=self._loop,
            args=(self._stop_event,),
            name="machine-monitor",
            daemon=True,
        )
        self._worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None

    def sample(self) -> MachineSnapshot:
        _memory: Any = psutil.virtual_memory()
        _swap: Any = psutil.swap_memory()
        _disk: Any = psutil.disk_usage("/")

        # The machine may still be readable when the process or network is not
        _extra: dict[str, Any] = {}
        try:
            _process: psutil.Process = self._process or psutil.Process()
            with _process.oneshot():
                _extra["proc_mem_mb"] = round(_process.memory_info().rss / self._mb)
                _extra["proc_mem_percent"] = round(_process.memory_percent(), 2)
                _extra["proc_cpu_percent"] = round(_process.cpu_percent(interval=None), 2)
                _extra["proc_workers"] = _process.num_threads()
        except Exception as e:
            self.logger.warning(f"machine process read failed: {type(e).__name__}")
        try:
            _counters: Any = psutil.net_io_counters()
            _extra["net_sent_mb"] = round(_counters.bytes_sent / self._mb)
            _extra["net_recv_mb"] = round(_counters.bytes_recv / self._mb)
        except Exception as e:
            self.logger.warning(f"machine network read failed: {type(e).__name__}")

        _kernel: float | None = self._kernel_used_percent()
        _mem_percent: float = _memory.percent if _kernel is None else _kernel
        return MachineSnapshot(
            timestamp=time.time(),
            cpu_percent=psutil.cpu_percent(interval=None),
            mem_percent=_mem_percent,
            mem_used_mb=round(_memory.total * _mem_percent / 100 / self._mb),
            mem_total_mb=round(_memory.total / self._mb),
            swap_percent=_swap.percent,
            disk_percent=_disk.percent,
            disk_used_mb=round(_disk.used / self._mb),
            disk_total_mb=round(_disk.total / self._mb),
            **_extra,
        )

    def record(self) -> None:
        try:
            _snapshot: MachineSnapshot = self.sample()
        except Exception as e:
            self.logger.warning(f"machine sample failed: {type(e).__name__}")
            return
        with self._lock:
            self._snapshots.append(_snapshot)
            try:
                self._persist(_snapshot)
            except OSError as e:
                self.logger.warning(f"machine snapshot not saved: {type(e).__name__}")

    def snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            _items: list[MachineSnapshot] = list(self._snapshots)
        if hours is not None:
            _since: float = time.time() - hours * 3600
            _items = [_s for _s in _items if _s.timestamp >= _since]
        return [asdict(_s) for _s in _items]

    # ---------- Private methods ----------
    def _loop(
        self,
        stop: threading.Event,
    ) -> None:
        _delay: float = min(self._warmup_seconds, self.setting.interval_seconds)
        while not stop.wait(_delay):
            self.record()
            _delay = self.setting.interval_seconds

    def _load(self) -> None:
        if not self.path.exists():
            return
        _since: float = time.time() - self.setting.retention_hours * 3600
        with self._lock:
            self._snapshots.clear()
            for _line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    _snapshot: MachineSnapshot = MachineSnapshot(**json.loads(_line))
                except (ValueError, TypeError):
                    continue
                if _snapshot.timestamp >= _since:
                    self._snapshots.append(_snapshot)
            self._rewrite()

    def _persist(
        self,
        snapshot: MachineSnapshot,
    ) -> None:
        # Appending is cheap, the file is cut back once it holds twice what is kept
        self._appended += 1
        if self._appended >= self.setting.max_snapshots:
            self._rewrite()
            return
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        with self.path.open("a", encoding="utf-8") as _handle:
            _handle.write(json.dumps(asdict(snapshot)) + "\n")

    def _rewrite(self) -> None:
        self._appended = 0
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        _temp: Path = self.path.with_suffix(".tmp")
        _temp.write_text(
            "".join(json.dumps(asdict(_s)) + "\n" for _s in self._snapshots),
            encoding="utf-8",
        )
        _temp.replace(self.path)

    @staticmethod
    def _kernel_used_percent() -> float | None:
        # psutil counts file cache and compressed pages as used on macOS, ask the kernel instead
        if sys.platform != "darwin":
            return None
        try:
            _libc: ctypes.CDLL = ctypes.CDLL(ctypes.util.find_library("c"))
            _value: ctypes.c_int = ctypes.c_int(0)
            _size: ctypes.c_size_t = ctypes.c_size_t(ctypes.sizeof(_value))
            if _libc.sysctlbyname(
                b"kern.memorystatus_level",
                ctypes.byref(_value),
                ctypes.byref(_size),
                None,
                0,
            ):
                return None
        except (OSError, AttributeError, TypeError):
            return None
        return 100.0 - _value.value if 0 <= _value.value <= 100 else None
