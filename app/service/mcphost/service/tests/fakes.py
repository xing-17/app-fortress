from __future__ import annotations

from typing import Any

from app.service.node.client.node import NodeClient
from app.service.node.dra import DRADataResult
from app.service.node.service.errors import NodeDatasetNotFoundError, NodeSourceNotFoundError


class FakeNodeClient(NodeClient):
    """Canned answers; set `raises` to make every call fail with that error."""

    def __init__(self) -> None:
        self.raises: Exception | None = None
        self.closed = False
        self.calls: list[tuple[str, tuple]] = []
        self.callers: list[str | None] = []
        self.sources: list[dict[str, Any]] = [{"name": "src"}]
        self.datasets: list[dict[str, Any]] = [
            {
                "source": "src",
                "dataset": "src.alpha",
                "name": "alpha",
                "description": "Alpha dataset",
                "frequency": "daily",
                "partitions": ["date"],
                "provider": "fake",
            },
        ]
        self.definitions: list[dict[str, Any]] = []
        self.qualities: list[dict[str, Any]] = []
        self.assetfiles: list[dict[str, Any]] = []
        self.runs: list[dict[str, Any]] = []
        self.run: dict[str, Any] = {"id": "run_1", "status": "running"}
        self.result = DRADataResult(columns=["a"], types=["BIGINT"], rows=[[1]])
        self.node_health: dict[str, Any] = {"state": "running", "is_running": True}
        self.snapshots: list[dict[str, Any]] = []
        self.logs: list[dict[str, Any]] = []
        self.node_logs: list[dict[str, Any]] = []
        self.system_logs: list[dict[str, Any]] = []

    def _call(self, name: str, *args: Any) -> None:
        self.calls.append((name, args))
        if self.raises is not None:
            raise self.raises

    def list_sources(self):
        self._call("list_sources")
        return self.sources

    def get_source(self, source):
        self._call("get_source", source)
        for _s in self.sources:
            if _s["name"] == source:
                return _s
        raise NodeSourceNotFoundError(f"Source '{source}' not found on this node")

    def list_logs(self, source, limit=None):
        self._call("list_logs", source, limit)
        if not any(s["name"] == source for s in self.sources):
            raise NodeSourceNotFoundError(f"Source '{source}' not found on this node")
        return list(self.logs)

    def list_node_logs(self, limit=None):
        self._call("list_node_logs", limit)
        return list(self.node_logs)

    def list_system_logs(self, limit=None):
        self._call("list_system_logs", limit)
        return list(self.system_logs)

    def list_datasets(self, source=None):
        self._call("list_datasets", source)
        if source is None:
            return self.datasets
        _items = [d for d in self.datasets if d["source"] == source]
        if not _items:
            raise NodeSourceNotFoundError(f"Source '{source}' not found on this node")
        return _items

    def get_dataset(self, source, dataset):
        self._call("get_dataset", source, dataset)
        for _d in self.datasets:
            if _d["dataset"] == f"{source}.{dataset}":
                return _d
        raise NodeDatasetNotFoundError(f"Dataset '{source}.{dataset}' not found on this node")

    def list_assetfiles(self, source, dataset, since=None, until=None):
        self._call("list_assetfiles", source, dataset)
        return list(self.assetfiles)

    def list_qualities(self, source, dataset, since=None, until=None):
        self._call("list_qualities", source, dataset)
        return list(self.qualities)

    def page_assetfiles(self, source, dataset, limit, offset=0):
        self._call("page_assetfiles", source, dataset, limit, offset)
        _newest = sorted(self.assetfiles, key=lambda f: f.get("modified_at") or 0, reverse=True)
        return {"items": _newest[offset : offset + limit], "total": len(_newest)}

    def page_qualities(self, source, dataset, limit, offset=0):
        self._call("page_qualities", source, dataset, limit, offset)
        _newest = sorted(self.qualities, key=lambda r: r["assetfile"].get("modified_at") or 0, reverse=True)
        return {"items": _newest[offset : offset + limit], "total": len(_newest)}

    def list_definitions(self, source, dataset):
        self._call("list_definitions", source, dataset)
        return self.definitions

    def list_runs(self, source, dataset, status=None, limit=None):
        self._call("list_runs", source, dataset, status, limit)
        return list(self.runs)

    def submit_dataset_run(self, source, dataset, params=None):
        self._call("submit_dataset_run", source, dataset, params)
        return self.run

    def get_dataset_run(self, source, dataset, id):
        self._call("get_dataset_run", source, dataset, id)
        return self.run

    def query(self, sql, caller=None):
        self._call("query", sql)
        self.callers.append(caller)
        return self.result

    def health(self):
        self._call("health")
        return self.node_health

    def list_machine_snapshots(self, hours=None):
        self._call("list_machine_snapshots", hours)
        return list(self.snapshots)

    def close(self):
        self.closed = True
