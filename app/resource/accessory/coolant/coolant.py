from __future__ import annotations

import time
from dataclasses import dataclass

from app.resource.accessory._common._base import BaseAccessory


@dataclass(kw_only=True)
class Coolant(BaseAccessory):
    """
    Coolant accessory that pauses execution for a fixed interval.

    Args:
    -----------
        interval (float):
            Cooling interval in seconds, default is 0.0

    Methods:
    -----------
        run() -> None:
            Sleep for `interval` seconds if greater than 0, then log the result.

    """

    # [Inherited] id: str
    # [Inherited] logstream: LogStream | None
    interval: float = 0.0

    def __post_init__(self) -> None:
        if self.interval < 0:
            raise ValueError("interval must be greater than or equal to 0")

    def run(self) -> None:
        if self.interval > 0:
            time.sleep(self.interval)
            self.debug(f"coolant {self.interval}s OK.")
