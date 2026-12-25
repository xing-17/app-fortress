from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal


@dataclass(
    kw_only=True,
    frozen=True,
)
class TaskDefinition:
    """
    A scheduled task: a timer trigger whose payload is the engine event it sends.

    Attributes:
    ----------
        function (str):
            Function the trigger invokes, the engine records it as the owner of the runs.
        trigger (str):
            Trigger name.
        cron (str):
            Cron expression or `@every <n><unit>`.
        enabled (bool):
            Whether the trigger fires.
        source (str):
            Source of the event.
        action (str):
            `run`, `compact` or `manifest`.
        datasets (Any):
            Dataset patterns of the event, None is every dataset.
        error (str):
            Why the payload could not be read, "" when it could.

    """

    function: str
    trigger: str
    cron: str
    enabled: bool
    source: str = ""
    action: str = "run"
    datasets: Any = None
    error: str = ""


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
