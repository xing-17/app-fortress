from __future__ import annotations

from dataclasses import dataclass

from app.internal.abstract.domain import IAbstractDomain


@dataclass(kw_only=True, frozen=True)
class MachineSnapshot(IAbstractDomain):
    """
    One reading of the host machine, immutable

    Network counters are totals since boot, the reader takes the difference between two
    snapshots to get a rate. The `proc_*` and `net_*` fields are None when that part could
    not be read.

    Attributes:
    ----------
        timestamp (float): Epoch seconds the reading was taken
        cpu_percent (float): CPU usage of the machine
        mem_percent (float): Memory usage of the machine
        mem_used_mb (int): Memory in use in MB
        mem_total_mb (int): Memory installed in MB
        swap_percent (float): Swap usage
        disk_percent (float): Usage of the root disk
        disk_used_mb (int): Root disk in use in MB
        disk_total_mb (int): Root disk size in MB
        proc_mem_mb (int | None): Resident memory of this process in MB
        proc_mem_percent (float | None): Share of the machine memory held by this process
        proc_cpu_percent (float | None): CPU usage of this process, 100 is one full core
        proc_workers (int | None): Threads of this process
        net_sent_mb (int | None): Bytes sent since boot, in MB
        net_recv_mb (int | None): Bytes received since boot, in MB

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
