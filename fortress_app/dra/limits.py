from __future__ import annotations

from dataclasses import dataclass


@dataclass(
    kw_only=True,
    frozen=True,
)
class DRALimits:
    """
    Resource limits of one DRA session.

    Attributes:
    ----------
        timeout_seconds (float):
            Wall-clock limit of one query.
        max_rows (int):
            Row cap of a result, more are dropped and the result is marked truncated.
        max_result_mb (float):
            Size cap of a result, like `max_rows`.
        memory_limit_mb (int):
            Memory of the engine, nothing spills to disk.
        threads (int):
            Engine threads.

    """

    timeout_seconds: float = 180.0
    max_rows: int = 50_000
    max_result_mb: float = 128.0
    memory_limit_mb: int = 1024
    threads: int = 2
