from __future__ import annotations

from dataclasses import dataclass

from app.internal.abstract.domain import IAbstractDomain


@dataclass(kw_only=True, frozen=True)
class DRALimits(IAbstractDomain):
    """
    Resource limits of one DRA session

    Attributes:
    ----------
        timeout_seconds (float):
            Wall-clock limit of one query, the query is interrupted when exceeded, default is 120
        max_rows (int):
            Row cap of one result, extra rows are dropped and the result is marked truncated, default is 10_000
        max_result_mb (float):
            Size cap of one result in MB, extra rows are dropped and the result is marked truncated, default is 128
        memory_limit_mb (int):
            Memory limit of the engine, only covers buffer-managed operators, default is 1024
        threads (int):
            Worker threads of the engine, default is 2

    """

    timeout_seconds: float = 120.0
    max_rows: int = 10_000
    max_result_mb: float = 128.0
    memory_limit_mb: int = 1024
    threads: int = 2

    def __post_init__(self) -> None:
        if not self.timeout_seconds > 0:
            raise ValueError("DRALimits: timeout_seconds must be greater than 0")
        if self.max_rows < 1:
            raise ValueError("DRALimits: max_rows must be at least 1")
        if not self.max_result_mb > 0:
            raise ValueError("DRALimits: max_result_mb must be greater than 0")
        if self.memory_limit_mb < 16:
            raise ValueError("DRALimits: memory_limit_mb must be at least 16")
        if self.threads < 1:
            raise ValueError("DRALimits: threads must be at least 1")
