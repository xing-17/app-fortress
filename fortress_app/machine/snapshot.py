from __future__ import annotations

from dataclasses import dataclass


@dataclass(
    kw_only=True,
    frozen=True,
)
class MachineSnapshot:
    """
    One reading of the host machine.

    Network counters are totals since boot. The `proc_*` and `net_*` fields are None when that part could not
    be read.

    Attributes:
    ----------
        timestamp (float):
            Epoch seconds of the reading.
        cpu_percent (float):
            CPU usage of the machine.
        mem_percent (float):
            Memory usage of the machine.
        mem_used_mb (int):
            Memory in use.
        mem_total_mb (int):
            Memory installed.
        swap_percent (float):
            Swap usage.
        disk_percent (float):
            Usage of the root disk.
        disk_used_mb (int):
            Root disk in use.
        disk_total_mb (int):
            Root disk size.
        proc_mem_mb (int | None):
            Resident memory of the node process.
        proc_mem_percent (float | None):
            Share of the machine memory held by the node.
        proc_cpu_percent (float | None):
            CPU usage of the node, 100 is one core.
        proc_workers (int | None):
            Threads of the node.
        net_sent_mb (int | None):
            Sent since boot.
        net_recv_mb (int | None):
            Received since boot.

    """

    timestamp: float
    cpu_percent: float
    mem_percent: float
    mem_used_mb: int
    mem_total_mb: int
    swap_percent: float
    disk_percent: float
    disk_used_mb: int
    disk_total_mb: int
    proc_mem_mb: int | None = None
    proc_mem_percent: float | None = None
    proc_cpu_percent: float | None = None
    proc_workers: int | None = None
    net_sent_mb: int | None = None
    net_recv_mb: int | None = None
