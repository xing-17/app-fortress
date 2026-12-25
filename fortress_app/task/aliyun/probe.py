from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, ClassVar

from alibabacloud_fc20230330 import models as fc_models
from alibabacloud_fc20230330.client import Client as FCClient
from alibabacloud_sls20201230 import models as sls_models
from alibabacloud_sls20201230.client import Client as SLSClient
from alibabacloud_tea_openapi import models as openapi_models
from fortress_region.identity.aliyun.identity import AliyunIdentity

from fortress_app.setting import TaskSetting
from fortress_app.task._common import BaseTaskProbe, TaskDefinition, TaskInvocation


class AliyunTaskProbe(BaseTaskProbe):
    """
    Function Compute timer triggers and async tasks, function logs from SLS.

    Needs `fc:ListTriggers`, `fc:ListAsyncTasks` and read on the log store, nothing that shows function
    settings (they hold secrets). Async tasks are recorded only for functions with async tasks turned on.

    Args:
    ----------
        setting (TaskSetting):
            Region, account, functions and log store.
        fc (Any | None):
            FC client, built from the credential chain when omitted.
        sls (Any | None):
            SLS client, built when the setting has a log project.

    """

    # ---------- Class variables ----------
    _states: ClassVar[dict[str, str]] = {
        "Succeeded": "succeeded",
        "Failed": "failed",
        "Stopped": "failed",
        "Expired": "failed",
        "Invalid": "failed",
    }
    _page_size: ClassVar[int] = 50
    _max_pages: ClassVar[int] = 4

    # ---------- Instance variables ----------
    setting: TaskSetting
    _fc: Any
    _sls: Any

    def __init__(
        self,
        setting: TaskSetting,
        fc: Any | None = None,
        sls: Any | None = None,
    ) -> None:
        self.setting = setting
        self._fc = fc
        self._sls = sls

    # ---------- Public methods ----------
    def definitions(self) -> list[TaskDefinition]:
        _result: list[TaskDefinition] = []
        for _function in self.setting.functions:
            _token: str | None = None
            while True:
                _body: Any = (
                    self._fc_client()
                    .list_triggers(
                        _function,
                        fc_models.ListTriggersRequest(
                            limit=self._page_size,
                            next_token=_token,
                        ),
                    )
                    .body
                )
                for _trigger in _body.triggers or []:
                    if _trigger.trigger_type != "timer":
                        continue
                    _result.append(
                        self._definition(
                            _function,
                            _trigger.trigger_name,
                            _trigger.trigger_config,
                        )
                    )
                _token = _body.next_token
                if not _token:
                    break
        return _result

    def invocations(
        self,
        function: str,
        since: datetime,
    ) -> list[TaskInvocation]:
        _result: list[TaskInvocation] = []
        _token: str | None = None
        for _ in range(self._max_pages):
            _body: Any = (
                self._fc_client()
                .list_async_tasks(
                    function,
                    fc_models.ListAsyncTasksRequest(
                        include_payload=True,
                        limit=self._page_size,
                        next_token=_token,
                        sort_order_by_time="desc",
                        started_time_begin=int(since.timestamp() * 1000),
                    ),
                )
                .body
            )
            _result.extend(self._invocation(function, _task) for _task in _body.tasks or [])
            _token = _body.next_token
            if not _token:
                break
        return sorted(_result, key=lambda _i: _i.started_at, reverse=True)

    def logs(
        self,
        function: str,
        since: datetime,
        until: datetime,
        limit: int,
    ) -> list[dict[str, Any]]:
        if self.setting.sls_project is None:
            return []
        _response: Any = self._sls_client().get_logs(
            self.setting.sls_project,
            self.setting.sls_logstore,
            sls_models.GetLogsRequest(
                from_=int(since.timestamp()),
                to=int(until.timestamp()),
                query=f'functionName: "{function}"',
                line=limit,
                reverse=True,
            ),
        )
        return [
            {
                "ts": datetime.fromtimestamp(int(_row.get("__time__", 0)), timezone.utc).isoformat(),
                "message": _row.get("message", ""),
                "instance_id": _row.get("instanceID", ""),
            }
            for _row in _response.body or []
        ]

    # ---------- Private methods ----------
    def _config(
        self,
        endpoint: str,
    ) -> openapi_models.Config:
        return openapi_models.Config(
            credential=AliyunIdentity.default().get_client(),
            endpoint=endpoint,
            region_id=self.setting.region,
        )

    def _fc_client(self) -> Any:
        if self._fc is None:
            _network: str = "-internal" if self.setting.in_vpc else ""
            _host: str = f"{self.setting.account_id}.{self.setting.region}{_network}.fc.aliyuncs.com"
            self._fc = FCClient(self._config(_host))
        return self._fc

    def _sls_client(self) -> Any:
        if self._sls is None:
            _network: str = "-intranet" if self.setting.in_vpc else ""
            self._sls = SLSClient(self._config(f"{self.setting.region}{_network}.log.aliyuncs.com"))
        return self._sls

    def _definition(
        self,
        function: str,
        trigger: str,
        config: str,
    ) -> TaskDefinition:
        _cron: str = ""
        _enabled: bool = False
        try:
            _config: dict[str, Any] = json.loads(config)
            _cron = _config.get("cronExpression", "")
            _enabled = bool(_config.get("enable", False))
            _event: dict[str, Any] = json.loads(_config.get("payload") or "{}")
            _source: dict[str, Any] = _event.get("source") or {}
            _name: str = _source.get("name") or _source.get("provider") or ""
            return TaskDefinition(
                function=function,
                trigger=trigger,
                cron=_cron,
                enabled=_enabled,
                source=_name,
                action=_event.get("action") or "run",
                datasets=_event.get("datasets"),
                error="" if _name else "payload names no source",
            )
        except (ValueError, TypeError, AttributeError) as e:
            return TaskDefinition(
                function=function,
                trigger=trigger,
                cron=_cron,
                enabled=_enabled,
                error=f"cannot read the trigger: {type(e).__name__}",
            )

    def _invocation(
        self,
        function: str,
        task: Any,
    ) -> TaskInvocation:
        _trigger: str = ""
        try:
            _trigger = json.loads(task.task_payload or "{}").get("triggerName", "")
        except (ValueError, TypeError, AttributeError):
            _trigger = ""
        _state: str = self._states.get(task.status, "running")
        return TaskInvocation(
            task_id=task.task_id,
            function=function,
            trigger=_trigger,
            state=_state,
            started_at=datetime.fromtimestamp((task.started_time or 0) / 1000, timezone.utc),
            finished_at=(
                datetime.fromtimestamp(task.end_time / 1000, timezone.utc)
                if task.end_time and _state != "running"
                else None
            ),
            retries=task.already_retried_times or 0,
            error=(task.task_error_message or "")[:500],
        )
