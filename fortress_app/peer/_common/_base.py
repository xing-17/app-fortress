from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any


class BasePeer(ABC):
    """
    A node as the primary one talks to it, itself or another one, with the same JSON-like answers.

    Args:
    ----------
        name (str):
            Node name.
        description (str):
            What the AI and the web are told about it.
        endpoint (str):
            Where it is, "" for this node.

    Methods:
    ----------
        status() / datasets() / dataset(vault, source, dataset):
            See `NodeService`.
        runs(vault, source, dataset, status=None, limit=20) / run(vault, source, dataset, run_id):
            Run records.
        submit_query(caller, sql, page_rows) / fetch_query(caller, query_id, cursor, page_rows):
            Query as `caller`, who gets its own session and results.
        task_logs(function, since=None, until=None, limit=200) / logs(limit=200) / machine_snapshots(hours=None):
            What happened on it.
        close() -> None:
            Release the connection.

    """

    # ---------- Instance variables ----------
    name: str
    description: str
    endpoint: str

    def __init__(
        self,
        name: str,
        description: str = "",
        endpoint: str = "",
    ) -> None:
        self.name = name
        self.description = description
        self.endpoint = endpoint

    # ---------- Public methods ----------
    @abstractmethod
    def status(self) -> dict[str, Any]: ...

    @abstractmethod
    def datasets(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def dataset(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def runs(
        self,
        vault: str,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def run(
        self,
        vault: str,
        source: str,
        dataset: str,
        run_id: str,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def submit_query(
        self,
        caller: str,
        sql: str,
        page_rows: int | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def fetch_query(
        self,
        caller: str,
        query_id: str,
        cursor: int = 0,
        page_rows: int | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def task_logs(
        self,
        function: str,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def logs(
        self,
        limit: int = 200,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def machine_snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]: ...

    def close(self) -> None:
        return None
