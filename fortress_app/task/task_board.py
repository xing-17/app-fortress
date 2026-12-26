from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatchcase
from typing import Any

from fortress_region.protocol import RunRecord, RunStatus

from fortress_app.catalog import NodeCatalog
from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.setting import TaskSetting
from fortress_app.task._common import BaseTaskProbe, TaskDefinition, TaskInvocation
from fortress_app.task.task_cron import TaskCron
from fortress_app.task.task_judge import TaskJudge, TaskVerdict


class TaskBoard:
    """
    The current cycle of every scheduled task, computed when read and cached for `setting.cache_seconds`.

    Args:
    ----------
        setting (TaskSetting):
            The schedules, grace, streak and cache.
        probe (BaseTaskProbe):
            The compute platform.
        catalog (NodeCatalog):
            The vault records.
        logger (logging.Logger):
            Where a failing platform call is reported.
        clock (Callable[[], datetime]):
            Current time in UTC, replaceable for tests.

    Methods:
    ----------
        board() -> list[dict]:
            Every task with its state, attention, last and next fire time.
        logs(function, since=None, until=None, limit=200) -> list[dict]:
            Log lines of a task function, the last day by default.

    """

    # ---------- Instance variables ----------
    setting: TaskSetting
    probe: BaseTaskProbe
    catalog: NodeCatalog
    logger: logging.Logger
    _clock: Callable[[], datetime]
    _cached: tuple[float, list[dict[str, Any]]] | None
    _lock: threading.Lock

    def __init__(
        self,
        setting: TaskSetting,
        probe: BaseTaskProbe,
        catalog: NodeCatalog,
        logger: logging.Logger,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.setting = setting
        self.probe = probe
        self.catalog = catalog
        self.logger = logger
        self._clock = clock
        self._cached = None
        self._lock = threading.Lock()

    # ---------- Public methods ----------
    def board(self) -> list[dict[str, Any]]:
        with self._lock:
            if self._cached is not None and time.monotonic() - self._cached[0] < self.setting.cache_seconds:
                return self._cached[1]
            _now: datetime = self._clock()
            _invocations: dict[str, list[TaskInvocation]] = {}
            _result: list[dict[str, Any]] = [
                self._task(_definition, _now, _invocations) for _definition in self._definitions()
            ]
            self._cached = (time.monotonic(), _result)
            return _result

    def logs(
        self,
        function: str,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        if all(_s.function != function for _s in self.setting.schedules):
            raise NodeNotFoundError(f"no task function {function!r}")
        if not 1 <= limit <= 1000:
            raise NodeBadRequestError("limit must be between 1 and 1000")
        _until: datetime = until or self._clock()
        _since: datetime = since or _until - timedelta(days=1)
        return self.probe.logs(
            function,
            _since,
            _until,
            limit,
        )

    # ---------- Private methods ----------
    def _definitions(self) -> list[TaskDefinition]:
        return [
            TaskDefinition(
                function=_s.function,
                trigger=_s.name,
                cron=_s.cron,
                enabled=_s.enabled,
                source=_s.source,
                vault=_s.vault or self.catalog.default_vault,
                action=_s.action,
                datasets=_s.datasets,
                timezone=_s.timezone,
            )
            for _s in self.setting.schedules
        ]

    def _task(
        self,
        definition: TaskDefinition,
        now: datetime,
        invocations: dict[str, list[TaskInvocation]],
    ) -> dict[str, Any]:
        _row: dict[str, Any] = {
            "function": definition.function,
            "trigger": definition.trigger,
            "cron": definition.cron,
            "timezone": definition.timezone,
            "enabled": definition.enabled,
            "vault": definition.vault,
            "source": definition.source,
            "action": definition.action,
        }
        try:
            _cron: TaskCron = TaskCron(definition.cron, definition.timezone)
            _fire_at: datetime = _cron.previous(now)
            _next_at: datetime = _cron.following(now)
        except (ValueError, KeyError) as e:
            return {**_row, "state": "unknown", "attention": [f"cron: {e}"]}

        try:
            # Far enough back to see a failure streak
            _lookback: datetime = _fire_at - (_next_at - _fire_at) * (self.setting.failure_streak + 1)
            if definition.function not in invocations:
                invocations[definition.function] = self.probe.invocations(definition.function, _lookback)
            _mine: list[TaskInvocation] = [
                _i for _i in invocations[definition.function] if _i.trigger == definition.trigger
            ]
            # Only a run writes records, those of other triggers of the function are not its own
            _names: list[str] = self._datasets(definition) if definition.action == "run" else []
            _records: list[RunRecord] = []
            _failed: list[str] = []
            _advanced: list[bool] = []
            for _name in _names:
                _latest: RunRecord | None = self._cycle_record(definition, _name, _fire_at)
                if _latest is None:
                    continue
                _records.append(_latest)
                if _latest.status == RunStatus.FAILED:
                    _failed.append(_name)
                if _latest.status == RunStatus.SUCCESS:
                    _moved: bool | None = self._advanced(definition, _name, _latest)
                    if _moved is not None:
                        _advanced.append(_moved)

            _verdict: TaskVerdict = TaskJudge.judge(
                definition,
                _fire_at,
                now,
                timedelta(minutes=self.setting.grace_minutes),
                _mine,
                _records,
                any(_advanced) if _advanced else None,
                self.setting.failure_streak,
            )
        except Exception as e:
            self.logger.warning(
                f"task status failed: {definition.function}/{definition.trigger}: {type(e).__name__}",
            )
            return {**_row, "state": "unknown", "attention": [f"status unavailable: {type(e).__name__}"]}

        _last: TaskInvocation | None = _mine[0] if _mine else None
        return {
            **_row,
            "state": str(_verdict.state),
            "attention": _verdict.attention,
            "fired_at": _fire_at.isoformat(),
            "next_at": _next_at.isoformat() if definition.enabled else None,
            "datasets": _names,
            "failed_datasets": _failed,
            "last_invocation": None
            if _last is None
            else {
                "task_id": _last.task_id,
                "state": _last.state,
                "started_at": _last.started_at.isoformat(),
                "finished_at": _last.finished_at.isoformat() if _last.finished_at else None,
                "retries": _last.retries,
                "error": _last.error,
            },
        }

    def _datasets(
        self,
        definition: TaskDefinition,
    ) -> list[str]:
        _known: list[str] = self.catalog.dataset_names(definition.vault, definition.source)
        if definition.datasets is None:
            return _known
        _items: list[str] = [_s.strip() for _s in definition.datasets]
        _include: list[str] = [_i for _i in _items if _i and not _i.startswith("!")]
        _exclude: list[str] = [_i[1:].strip() for _i in _items if _i.startswith("!")]
        # A literal name that never ran is kept, so a missing run is still seen
        _names: set[str] = {_i for _i in _include if not any(_c in _i for _c in "*?[")}
        _names.update(_n for _n in _known if not _include or any(fnmatchcase(_n, _p) for _p in _include))
        return sorted(_n for _n in _names if not any(fnmatchcase(_n, _p) for _p in _exclude))

    def _cycle_record(
        self,
        definition: TaskDefinition,
        dataset: str,
        fire_at: datetime,
    ) -> RunRecord | None:
        # The engine records the function name as the owner
        return next(
            (
                _r
                for _r in self.catalog.records(definition.vault, definition.source, dataset, fire_at - TaskJudge.slack)
                if _r.owner == definition.function
            ),
            None,
        )

    def _advanced(
        self,
        definition: TaskDefinition,
        dataset: str,
        record: RunRecord,
    ) -> bool | None:
        _key: tuple[str, str, str] = (definition.vault, definition.source, dataset)
        _new: list[str] = self.catalog.partitions_of(*_key, record.run_id)
        if not _new:
            return None
        _previous: RunRecord | None = self.catalog.latest_success(*_key, record)
        if _previous is None:
            return True
        _old: list[str] = self.catalog.partitions_of(*_key, _previous.run_id)
        return None if not _old else max(_new) > max(_old)
