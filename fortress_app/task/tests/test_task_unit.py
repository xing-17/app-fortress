from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from alibabacloud_sls20201230.models import GetLogsResponseBody

from fortress_app.catalog import NodeCatalog
from fortress_app.conftest import VaultKit
from fortress_app.setting import FortressSetting, ScheduleSetting, TaskSetting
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
from fortress_app.task.aws.probe import AwsTaskProbe

_NOW: datetime = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
_SETTING: TaskSetting = TaskSetting(
    region="cn-shanghai",
    account_id="1",
    schedules=[
        ScheduleSetting(
            name="daily",
            function="fn-demo",
            cron="0 0 * * * *",
            source="demo",
            datasets=["sample_*"],
        )
    ],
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

    def test_reads_event_bridge_expressions(self):
        # 2 = Monday in EventBridge, 18:00 Sydney is 07:00 UTC in January
        _cron: TaskCron = TaskCron("cron(0 18 ? * 2-6 *)", "Australia/Sydney")
        _saturday: datetime = datetime(2026, 1, 3, 3, 0, tzinfo=timezone.utc)
        assert _cron.previous(_saturday) == datetime(2026, 1, 2, 7, 0, tzinfo=timezone.utc)
        assert _cron.following(_saturday) == datetime(2026, 1, 5, 7, 0, tzinfo=timezone.utc)

    def test_rejects_what_it_cannot_read(self):
        with pytest.raises(ValueError):
            TaskCron("45 8 * * *")
        with pytest.raises(ValueError):
            TaskCron("cron(0 18 ? * FRI 2027)")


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
            [FortressSetting(name="v", kind="fortress", filesystem="local", bucket=str(vault_root))],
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
    def test_reads_invocations(self):
        _fc = SimpleNamespace(
            list_async_tasks=lambda function, request: SimpleNamespace(
                body=SimpleNamespace(
                    next_token=None,
                    tasks=[
                        SimpleNamespace(
                            task_id="sched_1",
                            task_payload=json.dumps({"triggerName": "daily", "payload": "{}"}),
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

        (_task,) = _probe.invocations("fn-demo", _NOW)
        assert (_task.trigger, _task.state, _task.retries, _task.error) == ("daily", "failed", 1, "boom")

    def test_pages_logs_within_the_sls_limit(self):
        _asked: list[tuple[int, int]] = []

        def _get_logs(project, logstore, request):
            _asked.append((request.line, request.offset))
            return SimpleNamespace(body=GetLogsResponseBody(data=[{"__time__": "1", "message": "m"}] * request.line))

        _probe: AliyunTaskProbe = AliyunTaskProbe(
            _SETTING.model_copy(update={"sls_project": "p", "sls_logstore": "s"}),
            sls=SimpleNamespace(get_logs=_get_logs),
        )

        assert len(_probe.logs("fn-demo", _NOW - timedelta(days=1), _NOW, 250)) == 250
        assert _asked == [(100, 0), (100, 100), (50, 200)]


class TestAwsTaskProbe:
    _setting: TaskSetting = TaskSetting(
        provider="aws",
        region="ap-southeast-2",
        schedules=[
            ScheduleSetting(
                name="job-demo-schedule",
                function="job-demo",
                cron="cron(0 18 ? * FRI *)",
                timezone="Australia/Sydney",
                source="demo",
            )
        ],
    )

    def test_reads_job_runs_since_and_their_output(self):
        _runs: list[dict[str, Any]] = [
            {"Id": "jr_2", "JobRunState": "TIMEOUT", "StartedOn": _NOW, "CompletedOn": _NOW, "ErrorMessage": "boom"},
            {"Id": "jr_1", "JobRunState": "SUCCEEDED", "StartedOn": _NOW - timedelta(days=30)},
        ]
        _events: list[dict[str, Any]] = [
            {"timestamp": 1_000, "message": "first\n", "logStreamName": "jr_2"},
            {"timestamp": 2_000, "message": "second\n", "logStreamName": "jr_2"},
        ]
        _probe: AwsTaskProbe = AwsTaskProbe(
            self._setting,
            glue=SimpleNamespace(get_job_runs=lambda **_: {"JobRuns": _runs, "NextToken": "older"}),
            logs=SimpleNamespace(
                get_paginator=lambda _: SimpleNamespace(paginate=lambda **_: [{"events": _events}]),
            ),
        )

        (_run,) = _probe.invocations("job-demo", _NOW - timedelta(days=1))
        assert (_run.trigger, _run.state, _run.error) == ("job-demo-schedule", "failed", "boom")
        _lines: list = _probe.logs("job-demo", _NOW - timedelta(days=1), _NOW, 1)
        assert [_l["message"] for _l in _lines] == ["second"]
