from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(
    kw_only=True,
    frozen=True,
)
class TaskDefinition:
    """
    A scheduled task, from a schedule of the setting.

    Attributes:
    ----------
        function (str):
            Function or Glue job the schedule starts, the engine records it as the owner of the runs.
        trigger (str):
            Schedule name.
        cron (str):
            Cron expression, see `TaskCron`.
        enabled (bool):
            Whether the schedule fires.
        source (str):
            Source it runs.
        vault (str):
            Vault it writes.
        action (str):
            `run`, `compact` or `manifest`.
        datasets (list[str] | None):
            Dataset patterns, None is every dataset.
        timezone (str):
            IANA zone of `cron`.

    """

    function: str
    trigger: str
    cron: str
    enabled: bool
    source: str = ""
    vault: str = ""
    action: str = "run"
    datasets: list[str] | None = None
    timezone: str = "UTC"


@dataclass(
    kw_only=True,
    frozen=True,
)
class TaskInvocation:
    """
    One invocation of a function as the platform records it.

    Attributes:
    ----------
        task_id (str):
            Id of the invocation.
        function (str):
            Function.
        trigger (str):
            Trigger that sent it, "" when it was not a timer.
        state (Literal["running", "succeeded", "failed"]):
            Outcome so far.
        started_at (datetime):
            Start, timezone-aware.
        finished_at (datetime | None):
            End, None while running.
        retries (int):
            Retries done.
        error (str):
            Error message.

    """

    task_id: str
    function: str
    trigger: str
    state: Literal["running", "succeeded", "failed"]
    started_at: datetime
    finished_at: datetime | None = None
    retries: int = 0
    error: str = ""
