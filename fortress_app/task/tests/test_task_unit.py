from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from fortress_app.catalog import NodeCatalog
from fortress_app.conftest import VaultKit
from fortress_app.setting import TaskSetting, VaultSetting
from fortress_app.task import (
    BaseTaskProbe,
    TaskBoard,
    TaskCron,
    TaskDefinition,
    TaskInvocation,
    TaskJudge,
    TaskState,
)
from fortress_app.task.aliyun.probe import AliyunTaskProbe

_NOW: datetime = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
_SETTING: TaskSetting = TaskSetting(
    region="cn-shanghai",
    account_id="1",
    functions=["fn-demo"],
    cache_seconds=0,
)


def _invocation(
    state: str = "succeeded",
    at: datetime = _NOW,
    error: str = "",
) -> TaskInvocation:
    return TaskInvocation(
        task_id="t",
        function="fn-demo",
        trigger="daily",
        state=state,
        started_at=at,
        error=error,
    )


class TestTaskCron:
    def test_fire_times_follow_the_time_zone(self):
        _cron: TaskCron = TaskCron("CRON_TZ=Asia/Shanghai 0 45 8 * * MON-FRI")
        # Saturday, so the last fire is Friday 08:45 Shanghai
        _saturday: datetime = datetime(2026, 1, 3, 3, 0, tzinfo=timezone.utc)
        assert _cron.previous(_saturday) == datetime(2026, 1, 2, 0, 45, tzinfo=timezone.utc)
        assert _cron.following(_saturday) == datetime(2026, 1, 5, 0, 45, tzinfo=timezone.utc)
        assert _cron.previous(datetime(2026, 1, 5, 0, 45, tzinfo=timezone.utc)) == datetime(
            2026, 1, 5, 0, 45, tzinfo=timezone.utc
        )

    def test_rejects_what_it_cannot_read(self):
        with pytest.raises(ValueError):
            TaskCron("45 8 * * *")


class TestTaskJudge:
    @pytest.mark.parametrize(
        ("invocations", "now_offset", "state"),
        [
            ([], 10, TaskState.PENDING),
            ([], 60, TaskState.MISSED),
            ([_invocation(at=_NOW - timedelta(days=1))], 60, TaskState.MISSED),
            ([_invocation("running")], 60, TaskState.RUNNING),
            ([_invocation("failed")], 60, TaskState.FUNCTION_FAILED),
        ],
    )
    def test_without_run_records(
        self,
        invocations: list[TaskInvocation],
        now_offset: int,
        state: TaskState,
    ):
        _verdict = TaskJudge.judge(
            TaskDefinition(function="fn-demo", trigger="daily", cron="", enabled=True, source="demo"),
            _NOW,
            _NOW + timedelta(minutes=now_offset),
            timedelta(minutes=30),
            invocations,
            [],
        )
        assert _verdict.state == state

    def test_streaks_and_token_errors_need_a_person(self):
        _definition: TaskDefinition = TaskDefinition(
            function="fn-demo",
            trigger="daily",
            cron="",
            enabled=True,
            source="demo",
        )
        _verdict = TaskJudge.judge(
            _definition,
            _NOW,
            _NOW,
            timedelta(minutes=30),
            [_invocation("failed", error="Token invalid")] * 3,
            [],
        )
        assert len(_verdict.attention) == 2


class _FakeProbe(BaseTaskProbe):
    def __init__(
        self,
        invocations: list[TaskInvocation],
    ) -> None:
        self._invocations = invocations

    def definitions(self) -> list[TaskDefinition]:
        return [
            TaskDefinition(
                function="fn-demo",
                trigger="daily",
                cron="0 0 * * * *",
                enabled=True,
                source="demo",
                datasets="sample_*",
            )
        ]

    def invocations(
        self,
        function: str,
        since: datetime,
    ) -> list[TaskInvocation]:
        return self._invocations

    def logs(self, function, since, until, limit):
        return []


class TestTaskBoard:
    def _board(
        self,
        vault_root: Path,
        invocations: list[TaskInvocation],
    ) -> dict[str, Any]:
        _catalog: NodeCatalog = NodeCatalog(
            [VaultSetting(name="v", filesystem="local", bucket=str(vault_root))],
            cache_seconds=0,
        )
        return TaskBoard(
            _SETTING,
            _FakeProbe(invocations),
            _catalog,
            logging.getLogger("test"),
        ).board()[0]

    def test_run_records_decide_the_cycle(
        self,
        vault_root: Path,
        kit: VaultKit,
    ):
        _now: datetime = datetime.now(timezone.utc)
        kit.write()
        _row: dict = self._board(vault_root, [_invocation(at=_now)])
        assert (_row["state"], _row["datasets"]) == ("success", ["sample_daily"])

        # The same partitions again bring nothing new
        kit.write()
        assert self._board(vault_root, [_invocation(at=_now)])["state"] == "no_new_data"

        with pytest.raises(RuntimeError):
            kit.dataset().run(params={"fail": True})
        _row = self._board(vault_root, [_invocation("failed", at=_now)])
        assert (_row["state"], _row["failed_datasets"]) == ("dataset_failed", ["sample_daily"])
        assert any("token expired" in _a for _a in _row["attention"])


class TestAliyunTaskProbe:
    def test_reads_task_definitions_and_invocations(self):
        _event: str = json.dumps({"source": {"provider": "tushare"}, "datasets": "full_*"})
        _fc = SimpleNamespace(
            list_triggers=lambda function, request: SimpleNamespace(
                body=SimpleNamespace(
                    next_token=None,
                    triggers=[
                        SimpleNamespace(
                            trigger_type="timer",
                            trigger_name="daily",
                            trigger_config=json.dumps(
                                {"cronExpression": "0 0 1 * * *", "enable": False, "payload": _event}
                            ),
                        ),
                        SimpleNamespace(trigger_type="http", trigger_name="web", trigger_config="{}"),
                    ],
                )
            ),
            list_async_tasks=lambda function, request: SimpleNamespace(
                body=SimpleNamespace(
                    next_token=None,
                    tasks=[
                        SimpleNamespace(
                            task_id="sched_1",
                            task_payload=json.dumps({"triggerName": "daily", "payload": _event}),
                            status="Failed",
                            started_time=1_000,
                            end_time=2_000,
                            already_retried_times=1,
                            task_error_message="boom",
                        )
                    ],
                )
            ),
        )
        _probe: AliyunTaskProbe = AliyunTaskProbe(_SETTING, fc=_fc)

        (_definition,) = _probe.definitions()
        assert (_definition.source, _definition.datasets, _definition.enabled) == ("tushare", "full_*", False)
        (_task,) = _probe.invocations("fn-demo", _NOW)
        assert (_task.trigger, _task.state, _task.retries, _task.error) == ("daily", "failed", 1, "boom")
