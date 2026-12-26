from __future__ import annotations

import fnmatch
import re
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, ClassVar

from fortress_app.errors import NodeBadRequestError, NodeNotFoundError, PeerUnauthorizedError, PeerUnavailableError
from fortress_app.portal.fleet import Fleet, NodeView


class Portal:
    """
    What the web console and MCP can ask about every node, answered one way for both.

    Lists and status come from the fleet's last look, so they work while a node is away, queries and records
    ask the node.

    Args:
    ----------
        fleet (Fleet):
            The nodes.

    Methods:
    ----------
        list_nodes() -> list[dict]:
            Name, description, region, reachability, vaults and sources of every node.
        today() -> dict:
            What needs a person, how the scheduled tasks went and when they run next.
        search_datasets(pattern="", source=None, node=None, limit=30) -> dict:
            Datasets matching keywords or a wildcard, across nodes.
        describe_dataset(dataset, node=None) -> dict:
            Columns, range, freshness, quality and an example query.
        query(caller, sql=None, node=None, query_id=None, cursor=0, page_rows=100) -> dict:
            Run a SELECT on one node, or the next page of it.
        list_runs(dataset, node=None, status=None, limit=20) / get_run(dataset, run_id, node=None) -> dict:
            Run records.

    """

    # ---------- Class variables ----------
    _max_search: ClassVar[int] = 1000
    _max_queries_kept: ClassVar[int] = 1000
    _failed_states: ClassVar[frozenset[str]] = frozenset({"missed", "function_failed", "dataset_failed", "interrupted"})
    _done_states: ClassVar[frozenset[str]] = frozenset({"success", "no_new_data"})
    _qualified: ClassVar[re.Pattern[str]] = re.compile(
        r"\b([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)\b"
    )

    # ---------- Instance variables ----------
    fleet: Fleet
    _query_nodes: OrderedDict[str, str]
    _lock: threading.Lock

    def __init__(
        self,
        fleet: Fleet,
    ) -> None:
        self.fleet = fleet
        # Which node holds a query, so paging needs only its id
        self._query_nodes = OrderedDict()
        self._lock = threading.Lock()

    # ---------- Public methods ----------
    def list_nodes(self) -> list[dict[str, Any]]:
        return [
            {
                "name": _v.name,
                "description": _v.description,
                "regions": _v.regions,
                "reachable": _v.reachable,
                "error": _v.error,
                "updated_at": _v.updated_at,
                "vaults": _v.vaults,
                "sources": [f"{_s['vault']}.{_s['name']}" for _s in _v.sources],
                "dataset_count": len(_v.datasets),
            }
            for _v in self.fleet.views()
        ]

    def today(self) -> dict[str, Any]:
        _views: list[NodeView] = self.fleet.views()
        _attention: list[dict[str, Any]] = []
        _tasks: dict[str, list[dict[str, Any]]] = {"failed": [], "succeeded": [], "other": []}
        _upcoming: list[dict[str, Any]] = []
        for _view in _views:
            if not _view.reachable:
                _attention.append(self._item(_view.name, _view.name, [f"node {_view.error}"]))
            if _view.status.get("tasks_error"):
                _attention.append(
                    self._item(_view.name, "tasks", [f"task status unavailable: {_view.status['tasks_error']}"])
                )
            _covered: set[str] = set()
            for _task in _view.tasks:
                _row: dict[str, Any] = {**_task, "node": _view.name, "stale": not _view.reachable}
                _state: str = _task.get("state", "unknown")
                if _state in self._failed_states:
                    _tasks["failed"].append(_row)
                elif _state in self._done_states:
                    _tasks["succeeded"].append(_row)
                else:
                    _tasks["other"].append(_row)
                _reasons: list[str] = list(_task.get("attention", []))
                if _state in self._failed_states or (_state == "unknown" and not _reasons):
                    _failed: list[str] = _task.get("failed_datasets", [])
                    _reasons.insert(0, f"{_state}: {', '.join(_failed)}" if _failed else _state)
                if _reasons:
                    _attention.append(self._item(_view.name, f"{_task['function']}/{_task['trigger']}", _reasons))
                _covered.update(
                    f"{_task.get('vault')}.{_task.get('source')}.{_d}" for _d in _task.get("failed_datasets", [])
                )
                if _task.get("next_at") and _view.reachable:
                    _upcoming.append(
                        {
                            "node": _view.name,
                            "function": _task["function"],
                            "trigger": _task["trigger"],
                            "next_at": _task["next_at"],
                        }
                    )
            for _source in _view.sources:
                for _dataset in _source.get("failed", []):
                    _full: str = f"{_source['vault']}.{_source['name']}.{_dataset}"
                    if _full not in _covered:
                        _attention.append(self._item(_view.name, _full, ["last run failed"]))
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "nodes": [
                {"name": _v.name, "reachable": _v.reachable, "error": _v.error, "updated_at": _v.updated_at}
                for _v in _views
            ],
            "attention": _attention,
            "tasks": _tasks,
            "next_runs": sorted(_upcoming, key=lambda _r: datetime.fromisoformat(_r["next_at"]))[:20],
        }

    def search_datasets(
        self,
        pattern: str = "",
        source: str | None = None,
        node: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        if not 1 <= limit <= self._max_search:
            raise NodeBadRequestError(f"limit must be between 1 and {self._max_search}")
        _views: list[NodeView] = [self.fleet.view(node)] if node else self.fleet.views()
        _words: str = pattern.strip().lower()
        _found: list[dict[str, Any]] = []
        for _view in _views:
            for _item in _view.datasets:
                if source and _item["source"] != source:
                    continue
                if not self._matches(_item, _words):
                    continue
                _found.append(
                    {
                        "node": _view.name,
                        "dataset": self._name(_item),
                        "description": _item.get("description", ""),
                        "frequency": _item.get("frequency", ""),
                        "queryable": _item.get("queryable", False),
                        "last_success": (_item.get("last_success") or {}).get("finished_at"),
                        "last_status": (_item.get("last_run") or {}).get("status"),
                    }
                )
        return {
            "datasets": _found[:limit],
            "total": len(_found),
            "truncated": len(_found) > limit,
            "unreachable": [_v.name for _v in _views if not _v.reachable],
        }

    def describe_dataset(
        self,
        dataset: str,
        node: str | None = None,
    ) -> dict[str, Any]:
        _node, _vault, _source, _name = self.locate(dataset, node)
        _full: str = f"{_vault}.{_source}.{_name}"
        _view: NodeView = self.fleet.view(_node)
        _stale: bool = False
        try:
            # A node known to be away is not waited for
            if not _view.reachable:
                raise PeerUnavailableError(f"node {_node} {_view.error}")
            _detail: dict[str, Any] = self.fleet.peer(_node).dataset(_vault, _source, _name)
            self.fleet.remember(_node, _full, _detail)
        except (PeerUnavailableError, PeerUnauthorizedError):
            _stale = True
            _detail = _view.details.get(_full) or next(_d for _d in _view.datasets if self._name(_d) == _full)
        _compact: dict[str, Any] = _detail.get("compact") or {}
        _origin: dict[str, Any] = _detail.get("origin") or {}
        _range: dict[str, Any] = _compact or _origin
        return {
            "node": _node,
            "dataset": _full,
            "description": _detail.get("description", ""),
            "frequency": _detail.get("frequency", ""),
            "partitions": _detail.get("partitions", []),
            "queryable": _detail.get("queryable", False),
            "rows": _compact.get("rows"),
            "range": {"min": _range.get("partition_min", ""), "max": _range.get("partition_max", "")},
            "last_success": _detail.get("last_success"),
            "last_run": _detail.get("last_run"),
            "columns": _detail.get("columns", []),
            "definition_count": len(_detail.get("definitions", [])),
            "quality": _detail.get("quality"),
            "example": self._example(
                _full,
                _detail.get("partitions", []),
                _range.get("partition_max", ""),
            )
            if _detail.get("queryable")
            else "",
            "stale": _stale,
            "updated_at": _view.updated_at if _stale else None,
        }

    def query(
        self,
        caller: str,
        sql: str | None = None,
        node: str | None = None,
        query_id: str | None = None,
        cursor: int = 0,
        page_rows: int | None = 100,
    ) -> dict[str, Any]:
        if query_id:
            _node: str = node or self._node_of_query(query_id)
            _page: dict[str, Any] = self.fleet.peer(_node).fetch_query(caller, query_id, cursor, page_rows)
        else:
            if not sql or not sql.strip():
                raise NodeBadRequestError("give sql, or the query_id of an earlier query")
            _node = node or self._node_of_sql(sql)
            _page = self.fleet.peer(_node).submit_query(caller, sql, page_rows)
        with self._lock:
            self._query_nodes[_page["query_id"]] = _node
            while len(self._query_nodes) > self._max_queries_kept:
                self._query_nodes.popitem(last=False)
        return {"node": _node, **_page}

    def list_runs(
        self,
        dataset: str,
        node: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        _node, _vault, _source, _name = self.locate(dataset, node)
        return {
            "node": _node,
            "dataset": f"{_vault}.{_source}.{_name}",
            "runs": self.fleet.peer(_node).runs(_vault, _source, _name, status, limit),
        }

    def get_run(
        self,
        dataset: str,
        run_id: str,
        node: str | None = None,
    ) -> dict[str, Any]:
        _node, _vault, _source, _name = self.locate(dataset, node)
        return {
            "node": _node,
            "dataset": f"{_vault}.{_source}.{_name}",
            "run": self.fleet.peer(_node).run(_vault, _source, _name, run_id),
        }

    def locate(
        self,
        dataset: str,
        node: str | None = None,
    ) -> tuple[str, str, str, str]:
        _parts: list[str] = dataset.strip().split(".")
        if len(_parts) != 3 or not all(_parts):
            raise NodeBadRequestError(f"dataset must be '<vault>.<source>.<dataset>', got {dataset!r}")
        _vault, _source, _name = _parts
        _full: str = f"{_vault}.{_source}.{_name}"
        _views: list[NodeView] = [self.fleet.view(node)] if node else self.fleet.views()
        _holding: list[str] = [_v.name for _v in _views if any(self._name(_d) == _full for _d in _v.datasets)]
        if len(_holding) == 1:
            return _holding[0], _vault, _source, _name
        if _holding:
            raise NodeBadRequestError(f"{dataset} is on nodes {', '.join(_holding)}, pass node")
        _away: list[str] = [_v.name for _v in _views if not _v.reachable]
        _hint: str = f", not answering: {', '.join(_away)}" if _away else ""
        raise NodeNotFoundError(f"no dataset {dataset}{_hint}")

    # ---------- Private methods ----------
    @staticmethod
    def _name(item: dict[str, Any]) -> str:
        return f"{item['vault']}.{item['source']}.{item['dataset']}"

    @staticmethod
    def _item(
        node: str,
        what: str,
        reasons: list[str],
    ) -> dict[str, Any]:
        return {"node": node, "what": what, "reasons": reasons}

    @staticmethod
    def _matches(
        item: dict[str, Any],
        pattern: str,
    ) -> bool:
        # A wildcard matches the name, plain words must all be in the name or description
        _short: str = f"{item['source']}.{item['dataset']}".lower()
        _full: str = f"{item['vault']}.{_short}".lower()
        if any(_c in pattern for _c in "*?["):
            return any(fnmatch.fnmatchcase(_n, pattern) for _n in (_full, _short, item["dataset"].lower()))
        _text: str = f"{_full} {item.get('description', '')}".lower()
        return all(_w in _text for _w in pattern.split())

    @staticmethod
    def _example(
        dataset: str,
        partitions: list[str],
        latest: str,
    ) -> str:
        _values: dict[str, str] = dict(_p.split("=", 1) for _p in latest.split("/") if "=" in _p)
        if not _values and len(partitions) == 1 and latest:
            _values = {partitions[0]: latest}
        _where: str = " AND ".join(
            f"{_k} = '{_v.replace(chr(39), chr(39) * 2)}'" for _k, _v in _values.items() if _k in partitions
        )
        return f"SELECT * FROM {dataset}{f' WHERE {_where}' if _where else ''} LIMIT 10"

    def _node_of_sql(
        self,
        sql: str,
    ) -> str:
        if len(self.fleet.names) == 1:
            return self.fleet.names[0]
        _named: set[str] = {".".join(_m) for _m in self._qualified.findall(sql.lower())}
        _holding: list[str] = [
            _v.name for _v in self.fleet.views() if any(self._name(_d) in _named for _d in _v.datasets)
        ]
        if len(_holding) != 1:
            raise NodeBadRequestError(f"pass node, one of {', '.join(self.fleet.names)}")
        return _holding[0]

    def _node_of_query(
        self,
        query_id: str,
    ) -> str:
        with self._lock:
            _node: str | None = self._query_nodes.get(query_id)
        if _node is not None:
            return _node
        if len(self.fleet.names) == 1:
            return self.fleet.names[0]
        raise NodeNotFoundError("no such query, pass the node it ran on or run it again")
