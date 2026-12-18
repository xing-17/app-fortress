from __future__ import annotations

import random
import time
from dataclasses import dataclass

from app.resource.accessory._common._base import BaseAccessory


@dataclass(kw_only=True)
class Jitter(BaseAccessory):
    """
    Jitter accessory that pauses execution for a random interval.

    Args:
    -----------
        min_seconds (float):
            Minimum number of seconds for the jitter delay, default is 0.0
        max_seconds (float):
            Maximum number of seconds for the jitter delay, default is 1.0

    Methods:
    -----------
        run() -> None:
            Sleep for a random duration in [min_seconds, max_seconds] if valid, then log the result.

    """

    # [Inherited] id: str
    # [Inherited] logstream: LogStream | None
    min_seconds: float = 0.0
    max_seconds: float = 0.5

    def __post_init__(self) -> None:
        if self.min_seconds < 0 or self.max_seconds < 0:
            _msg: str = "min_seconds and max_seconds must be greater than or equal to 0"
            raise ValueError(_msg)

    def run(self) -> None:
        if self.min_seconds >= 0.0 and self.max_seconds > 0.0:
            _interval = random.uniform(self.min_seconds, self.max_seconds)
            _rounded = round(_interval, 3)
            time.sleep(_rounded)
            self.debug(f"jit {_rounded}s OK.")
