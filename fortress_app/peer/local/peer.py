from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from pydantic_core import to_json

from fortress_app.peer._common import BasePeer
from fortress_app.service.service import NodeService


class LocalPeer(BasePeer):
    """
    This node, called in process. Answers are passed through JSON so they read like a remote one.

    Args:
    ----------
        service (NodeService):
            The running node.
        description (str):
            What the AI and the web are told about it.

    """

    # ---------- Instance variables ----------
    _service: NodeService

    def __init__(
        self,
        service: NodeService,
        description: str = "",
    ) -> None:
        super().__init__(
            service.setting.name,
            description,
        )
        self._service = service

    # ---------- Public methods ----------
    def status(self) -> dict[str, Any]:
        return self._plain(self._service.status())

    def datasets(self) -> list[dict[str, Any]]:
        return self._plain(self._service.datasets())

    def dataset(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        return self._plain(self._service.dataset(vault, source, dataset))

    def runs(
        self,
        vault: str,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        return self._plain(self._service.runs(vault, source, dataset, status, limit))

    def run(
        self,
        vault: str,
        source: str,
        dataset: str,
        run_id: str,
    ) -> dict[str, Any]:
        return self._plain(self._service.run(vault, source, dataset, run_id))

    def submit_query(
        self,
        caller: str,
        sql: str,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        return self._plain(self._service.submit_query(caller, sql, page_rows))

    def fetch_query(
        self,
        caller: str,
        query_id: str,
        cursor: int = 0,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        return self._plain(self._service.fetch_query(caller, query_id, cursor, page_rows))

    def task_logs(
        self,
        function: str,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self._plain(self._service.task_logs(function, since, until, limit))

    def logs(
        self,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self._plain(self._service.logs(limit))

    def machine_snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]:
        return self._plain(self._service.machine_snapshots(hours))

    # ---------- Private methods ----------
    @staticmethod
    def _plain(
        value: Any,
    ) -> Any:
        return json.loads(to_json(value, inf_nan_mode="null", bytes_mode="base64"))
