from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from types import TracebackType
from typing import Any

from app.service.node.dra.result import DRADataResult


class NodeClient(ABC):
    """
    How a host service (mcphost, webhost) talks to one node, whatever the transport

    Methods mirror `NodeService`, so every implementation answers the same questions with the
    same shapes and raises the same errors (`NodeSourceNotFoundError`, `NodeDatasetNotFoundError`,
    `NodeRunNotFoundError`, `NodeBusyError`, `NodeBadRequestError`, `DRARejectedError`, `DRAQueryError`,
    `DRAQueryTimeoutError`, `DRABusyError`). A remote implementation also raises `NodeUnauthorizedError`,
    `NodeUnavailableError` and `NodeUnknownError`.

    `since` and `until` are epoch seconds (`modified_at` of an assetfile, the start of the run that wrote it)
    or a datetime.

    Methods:
    ----------
        list_sources() -> list[dict]:
            Sources with their dataset names
        get_source(source) -> dict:
            One source with its dataset names
        list_logs(source, limit=None) -> list[dict]:
            Log events of a source, newest first, capped at `limit` when given
        list_node_logs(limit=None) -> list[dict]:
            Log events of the node itself, newest first, capped at `limit` when given
        list_system_logs(limit=None) -> list[dict]:
            Log events of the system log, newest first, capped at `limit` when given
        list_datasets(source=None) -> list[dict]:
            Datasets of one source or all
        get_dataset(source, dataset) -> dict:
            One dataset
        list_assetfiles(source, dataset, since=None, until=None) -> list[dict]:
            Data files of a dataset
        list_qualities(source, dataset, since=None, until=None) -> list[dict]:
            Each data file with its health shaped as a quality report, None when it has no health
        page_assetfiles(source, dataset, limit, offset=0) -> dict:
            One page of the data files, newest first, as `{"items": [...], "total": n}`
        page_qualities(source, dataset, limit, offset=0) -> dict:
            One page of the quality reports, newest first, the node reads the health of the page only
        list_definitions(source, dataset) -> list[dict]:
            The versions of the definition, oldest first, each with the partitions written under it,
            columns carry `description` and `unit`, empty when the dataset declares none
        list_runs(source, dataset, status=None, limit=None) -> list[dict]:
            Run records of a dataset, newest first, optionally of one status and capped at limit
        submit_dataset_run(source, dataset, params=None) -> dict:
            Start a run of a dataset in the background, returns its running record
        get_dataset_run(source, dataset, id) -> dict:
            Record of one run with its events, poll it until its status is success or failed
        query(sql, caller=None) -> DRADataResult:
            Run one SELECT on the node, as the identity this client holds, or as `caller` when
            that identity may delegate (the node names the principal `<identity>:<caller>`)
        list_machine_snapshots(hours=None) -> list[dict]:
            Snapshots of the node's host machine, oldest first, all of them or those of the last `hours`
        health() -> dict:
            Node state, does not need the node to be healthy
        close() -> None:
            Release what the client holds, a no-op by default

    """

    @abstractmethod
    def list_sources(self) -> list[dict[str, Any]]:
        """Sources with their dataset names."""

    @abstractmethod
    def get_source(
        self,
        source: str,
    ) -> dict[str, Any]:
        """One source with its dataset names."""

    @abstractmethod
    def list_logs(
        self,
        source: str,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Log events of a source, newest first."""

    @abstractmethod
    def list_node_logs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Log events of the node itself, newest first."""

    @abstractmethod
    def list_system_logs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Log events of the system log, newest first."""

    @abstractmethod
    def list_datasets(
        self,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        """Datasets of one source or all."""

    @abstractmethod
    def get_dataset(
        self,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        """One dataset."""

    @abstractmethod
    def list_assetfiles(
        self,
        source: str,
        dataset: str,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
    ) -> list[dict[str, Any]]:
        """Assetfiles of a dataset."""

    @abstractmethod
    def list_qualities(
        self,
        source: str,
        dataset: str,
        since: datetime | float | None = None,
        until: datetime | float | None = None,
    ) -> list[dict[str, Any]]:
        """Each data file with its health shaped as a quality report, None when it has no health."""

    @abstractmethod
    def page_assetfiles(
        self,
        source: str,
        dataset: str,
        limit: int,
        offset: int = 0,
    ) -> dict[str, Any]:
        """One page of the assetfiles, newest first, with the total count."""

    @abstractmethod
    def page_qualities(
        self,
        source: str,
        dataset: str,
        limit: int,
        offset: int = 0,
    ) -> dict[str, Any]:
        """One page of the quality reports, newest first, with the total count."""

    @abstractmethod
    def list_definitions(
        self,
        source: str,
        dataset: str,
    ) -> list[dict[str, Any]]:
        """The versions of the definition with the partitions written under each of them."""

    @abstractmethod
    def list_runs(
        self,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Run records of a dataset, newest first."""

    @abstractmethod
    def submit_dataset_run(
        self,
        source: str,
        dataset: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Start a run of a dataset in the background, returns its running record."""

    @abstractmethod
    def get_dataset_run(
        self,
        source: str,
        dataset: str,
        id: str,
    ) -> dict[str, Any]:
        """Record of one run."""

    @abstractmethod
    def query(
        self,
        sql: str,
        caller: str | None = None,
    ) -> DRADataResult:
        """Run one SELECT on the node."""

    @abstractmethod
    def list_machine_snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]:
        """Snapshots of the node's host machine, oldest first."""

    @abstractmethod
    def health(self) -> dict[str, Any]:
        """Node state."""

    def close(self) -> None:
        return None

    def __enter__(self) -> NodeClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
