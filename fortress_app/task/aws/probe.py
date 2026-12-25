from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, ClassVar

from botocore.exceptions import ClientError
from fortress_region.identity.aws.identity import AWSIdentity

from fortress_app.setting import TaskSetting
from fortress_app.task._common import BaseTaskProbe, TaskInvocation


class AwsTaskProbe(BaseTaskProbe):
    """
    Glue job runs, job output from CloudWatch Logs.

    Needs `glue:GetJobRuns` on the jobs and `logs:FilterLogEvents` on the output log group of Glue. A job
    run does not say what started it, so one started by hand counts for the schedule of the job too.

    Args:
    ----------
        setting (TaskSetting):
            Region and schedules.
        glue (Any | None):
            Glue client, built from the credential chain when omitted.
        logs (Any | None):
            CloudWatch Logs client, built from the credential chain when omitted.

    """

    # ---------- Class variables ----------
    _states: ClassVar[dict[str, str]] = {
        "SUCCEEDED": "succeeded",
        "FAILED": "failed",
        "ERROR": "failed",
        "TIMEOUT": "failed",
        "STOPPED": "failed",
        "EXPIRED": "failed",
    }
    _log_group: ClassVar[str] = "/aws-glue/jobs/output"
    _page_size: ClassVar[int] = 50
    _max_pages: ClassVar[int] = 4

    # ---------- Instance variables ----------
    setting: TaskSetting
    _glue: Any
    _logs: Any

    def __init__(
        self,
        setting: TaskSetting,
        glue: Any | None = None,
        logs: Any | None = None,
    ) -> None:
        self.setting = setting
        self._glue = glue
        self._logs = logs

    # ---------- Public methods ----------
    def invocations(
        self,
        function: str,
        since: datetime,
    ) -> list[TaskInvocation]:
        _result: list[TaskInvocation] = []
        _arguments: dict[str, Any] = {"JobName": function, "MaxResults": self._page_size}
        for _ in range(self._max_pages):
            _page: dict[str, Any] = self._glue_client().get_job_runs(**_arguments)
            _runs: list[dict[str, Any]] = _page.get("JobRuns", [])
            _recent: list[dict[str, Any]] = [_r for _r in _runs if _r["StartedOn"] >= since]
            _result.extend(self._invocation(function, _run) for _run in _recent)
            # Runs come newest first, an older one ends the search
            if len(_recent) < len(_runs) or not _page.get("NextToken"):
                break
            _arguments["NextToken"] = _page["NextToken"]
        return sorted(_result, key=lambda _i: _i.started_at, reverse=True)

    def logs(
        self,
        function: str,
        since: datetime,
        until: datetime,
        limit: int,
    ) -> list[dict[str, Any]]:
        _result: list[dict[str, Any]] = []
        for _run in self.invocations(function, since):
            if _run.started_at > until:
                continue
            _result.extend(self._run_logs(_run.task_id, since, until))
            if len(_result) >= limit:
                break
        return _result[:limit]

    # ---------- Private methods ----------
    def _glue_client(self) -> Any:
        if self._glue is None:
            self._glue = AWSIdentity.default().get_client("glue", region=self.setting.region)
        return self._glue

    def _logs_client(self) -> Any:
        if self._logs is None:
            self._logs = AWSIdentity.default().get_client("logs", region=self.setting.region)
        return self._logs

    def _run_logs(
        self,
        run_id: str,
        since: datetime,
        until: datetime,
    ) -> list[dict[str, Any]]:
        """The output of one job run, newest first."""
        try:
            _events: list[dict[str, Any]] = [
                _event
                for _page in self._logs_client()
                .get_paginator("filter_log_events")
                .paginate(
                    logGroupName=self._log_group,
                    logStreamNamePrefix=run_id,
                    startTime=int(since.timestamp() * 1000),
                    endTime=int(until.timestamp() * 1000),
                )
                for _event in _page.get("events", [])
            ]
        except ClientError as e:
            # The group is made by the first job run of the account
            if e.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                raise
            return []
        return [
            {
                "ts": datetime.fromtimestamp(_e["timestamp"] / 1000, timezone.utc).isoformat(),
                "message": _e.get("message", "").rstrip("\n"),
                "instance_id": _e.get("logStreamName", ""),
            }
            for _e in sorted(_events, key=lambda _e: _e["timestamp"], reverse=True)
        ]

    def _invocation(
        self,
        function: str,
        run: dict[str, Any],
    ) -> TaskInvocation:
        _state: str = self._states.get(run.get("JobRunState", ""), "running")
        return TaskInvocation(
            task_id=run["Id"],
            function=function,
            trigger=next((_s.name for _s in self.setting.schedules if _s.function == function), ""),
            state=_state,
            started_at=run["StartedOn"],
            finished_at=run.get("CompletedOn") if _state != "running" else None,
            retries=run.get("Attempt", 0),
            error=run.get("ErrorMessage", "")[:500],
        )
