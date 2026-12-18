from __future__ import annotations

from enum import StrEnum


class RunStatus(StrEnum):
    """
    State of a run.

    Values:
    ----------
        RUNNING: Started and not finished.
        SUCCESS: Finished, every file of the run is written.
        FAILED: Stopped by an error, or found interrupted after a restart.

    """

    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
