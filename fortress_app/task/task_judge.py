from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import ClassVar

from fortress_region.protocol import RunRecord, RunStatus

from fortress_app.task._common import TaskDefinition, TaskInvocation


class TaskState(StrEnum):
    """State of the current cycle of a task."""

    SUCCESS = "success"
    NO_NEW_DATA = "no_new_data"
    PENDING = "pending"
    RUNNING = "running"
    MISSED = "missed"
    FUNCTION_FAILED = "function_failed"
    DATASET_FAILED = "dataset_failed"
    INTERRUPTED = "interrupted"
    DISABLED = "disabled"
    UNKNOWN = "unknown"


@dataclass(
    kw_only=True,
    frozen=True,
)
class TaskVerdict:
    """
    What a cycle of a task came to.

    Attributes:
    ----------
        state (TaskState):
            State of the cycle.
        attention (list[str]):
            Why a person has to act, empty when nobody has to.

    """

    state: TaskState
    attention: list[str]


class TaskJudge:
    """
    Decide the state of a task from what the platform and the vault recorded, nothing is written back.

    Methods:
    ----------
        judge(definition, fire_at, now, grace, invocations, records, advanced, streak) -> TaskVerdict:
            `invocations` are those of the trigger, newest first, `records` the runs of its datasets in the
            cycle, `advanced` whether a successful run added a newer partition (None when unknown).

    """

    # ---------- Class variables ----------
    # Errors that a retry does not fix
    _manual_markers: ClassVar[tuple[str, ...]] = (
        "token",
        "quota",
        "permission",
        "权限",
        "积分",
        "频次",
        "每分钟",
        "每天",
        "手动",
        "provision",
    )
    # Clock differences between the trigger and the recorded start
    slack: ClassVar[timedelta] = timedelta(minutes=2)

    # ---------- Class methods ----------
    @classmethod
    def judge(
        cls,
        definition: TaskDefinition,
        fire_at: datetime,
        now: datetime,
        grace: timedelta,
        invocations: list[TaskInvocation],
        records: list[RunRecord],
        advanced: bool | None = None,
        streak: int = 3,
    ) -> TaskVerdict:
        if not definition.enabled:
            return TaskVerdict(
                state=TaskState.DISABLED,
                attention=[],
            )
        _cycle: list[TaskInvocation] = [_i for _i in invocations if _i.started_at >= fire_at - cls.slack]
        _state: TaskState = cls._state(
            definition,
            fire_at,
            now,
            grace,
            _cycle,
            records,
            advanced,
        )

        _attention: list[str] = []
        _done: list[TaskInvocation] = [_i for _i in invocations if _i.state != "running"]
        if len(_done) >= streak and all(_i.state == "failed" for _i in _done[:streak]):
            _attention.append(f"{streak} invocations failed in a row")
        _errors: list[str] = [_r.error for _r in records if _r.status == RunStatus.FAILED]
        _errors += [_i.error for _i in _cycle if _i.state == "failed"]
        for _error in _errors:
            if any(_m in _error.lower() for _m in cls._manual_markers):
                _attention.append(_error[:200])
                break
        if definition.error:
            _attention.append(definition.error)
        return TaskVerdict(
            state=_state,
            attention=_attention,
        )

    # ---------- Private methods ----------
    @classmethod
    def _state(
        cls,
        definition: TaskDefinition,
        fire_at: datetime,
        now: datetime,
        grace: timedelta,
        cycle: list[TaskInvocation],
        records: list[RunRecord],
        advanced: bool | None,
    ) -> TaskState:
        # A function without async tasks shows no invocations, its run records still prove it ran
        if not cycle and not records:
            return TaskState.PENDING if now - fire_at < grace else TaskState.MISSED
        _latest: TaskInvocation | None = cycle[0] if cycle else None
        if _latest is not None and _latest.state == "running":
            return TaskState.RUNNING

        # The last run of each dataset decides, a retry replaces the earlier one
        if any(_r.status == RunStatus.FAILED for _r in records):
            return TaskState.DATASET_FAILED
        if any(_r.status == RunStatus.RUNNING for _r in records):
            return TaskState.INTERRUPTED if _latest is not None else TaskState.RUNNING
        if _latest is not None and _latest.state == "failed":
            return TaskState.FUNCTION_FAILED
        if definition.action != "run":
            return TaskState.SUCCESS
        if not records:
            return TaskState.UNKNOWN
        if advanced is False or all(_r.row_count == 0 for _r in records):
            return TaskState.NO_NEW_DATA
        return TaskState.SUCCESS
