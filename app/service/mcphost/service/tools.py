from __future__ import annotations

import fnmatch
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, TypeVar

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.internal.logstream import LogStream
from app.internal.util.stopwatch import IStopwatch
from app.service.node.client.node import NodeClient
from app.service.node.service.errors import (
    CALLER_ERRORS,
    NodeBadRequestError,
    NodeDatasetNotFoundError,
    NodeSourceNotFoundError,
    NodeUnauthorizedError,
    NodeUnavailableError,
)

from .instructions import (
    _GET_QUALITY_DOC,
    _GET_RUN_DOC,
    _GET_SCHEMA_DOC,
    _INSTRUCTIONS,
    _LIST_DATASETS_DOC,
    _LIST_LOGS_DOC,
    _LIST_MACHINE_SNAPSHOTS_DOC,
    _LIST_NODES_DOC,
    _LIST_RUNS_DOC,
    _LIST_SOURCES_DOC,
    _QUERY_DOC,
    _SEARCH_DATASETS_DOC,
)

T = TypeVar("T")

_MAX_LOGGED_SQL = 500
_DEFAULT_QUALITY_LIMIT = 20
_MAX_QUALITY_LIMIT = 200
_DEFAULT_RUN_LIMIT = 20
_MAX_RUN_LIMIT = 100
_DEFAULT_LOG_LIMIT = 50
_MAX_LOG_LIMIT = 500
_DEFAULT_SEARCH_LIMIT = 30
_MAX_SEARCH_LIMIT = 100

# The node words these for the caller, the AI sees them as they are and can adjust its next call
_CALLER_ERRORS = tuple(CALLER_ERRORS)

# Not a node failure: the node answered that it does not hold the thing asked for
_NOT_FOUND = (NodeSourceNotFoundError, NodeDatasetNotFoundError)


def _failure_reason(error: Exception) -> str:
    # Fixed words, the detail (endpoint, message) stays in the log
    if isinstance(error, NodeUnauthorizedError):
        return "The node rejected the token of this host."
    if isinstance(error, NodeUnavailableError):
        return "The node is unreachable or too slow, try again later."
    return "Unexpected error in the node host."


class MCPGuard:
    """
    Runs one tool call: times it, logs it, and turns every failure into a `ToolError`

    Errors worded for the caller pass through with their message. Anything about the node itself
    (token, network, unexpected) gets a fixed message and the detail goes to the log only.

    """

    def __init__(
        self,
        log: LogStream,
    ) -> None:
        self._log = log

    def run(
        self,
        tool: str,
        arguments: dict[str, Any],
        func: Callable[[], T],
        metrics: Callable[[T], dict[str, float]] | None = None,
        caller: str | None = None,
    ) -> T:
        _meta: dict[str, Any] = {
            "tool": tool,
            "arguments": self._clip(arguments),
        }
        if caller is not None:
            _meta["caller"] = caller

        # Mark the start of the tool call in the log
        self._log.info(
            f"tool start: {tool}",
            metadata=_meta,
        )
        IStopwatch.tick()

        # Run the tool function and handle errors appropriately
        # Do not trim the error message for caller errors
        try:
            _res: T = func()
        except _CALLER_ERRORS as e:
            self._failed(_meta, e, IStopwatch.tock())
            raise ToolError(str(e)) from e
        except Exception as e:
            self._failed(_meta, e, IStopwatch.tock())
            raise ToolError(_failure_reason(e)) from e

        # Log the successful tool call with elapsed time
        _elapsed_ms: float = round(IStopwatch.tock() * 1000, 3)
        _values: dict[str, float] = {"elapsed_ms": _elapsed_ms}
        if metrics is not None:
            _values.update(metrics(_res))

        self._log.info(
            f"tool ok: {tool}",
            metadata=_meta,
            metrics=_values,
        )
        return _res

    def _failed(
        self,
        metadata: dict[str, Any],
        error: Exception,
        elapsed: float,
    ) -> None:
        _meta: dict[str, Any] = {
            **metadata,
            "error": type(error).__name__,
        }
        self._log.warning(
            f"tool failed: {metadata['tool']}",
            metadata=_meta,
            metrics={"elapsed_ms": round(elapsed * 1000, 3)},
        )

    @staticmethod
    def _clip(arguments: dict[str, Any]) -> dict[str, Any]:
        _res: dict[str, Any] = {}
        for _key, _value in arguments.items():
            if _value is None:
                continue
            if isinstance(_value, str) and len(_value) > _MAX_LOGGED_SQL:
                _value = _value[:_MAX_LOGGED_SQL]
            _res[_key] = _value
        return _res


def _caller_of(ctx: Context) -> str | None:
    # No HTTP request (in-process transport) means no authenticated user
    _request = ctx.request_context.request
    if _request is None:
        return None
    _principal = _request.scope.get("state", {}).get("principal")
    return _principal.name if _principal is not None else None


def _split(dataset: str) -> tuple[str, str]:
    # Split a dataset string into source and name components
    _source, _dot, _name = dataset.strip().partition(".")
    if not _dot or not _source or not _name or "." in _name:
        raise NodeBadRequestError(f"dataset must be '<source>.<dataset>', got {dataset!r}")
    return _source, _name


def _dataset_matcher(pattern: str) -> Callable[[dict[str, Any]], bool]:
    # A wildcard pattern matches the dataset name, plain words must all appear in name or description
    _pattern: str = pattern.strip().lower()
    if not _pattern:
        raise NodeBadRequestError("pattern must not be empty")

    if any(_c in _pattern for _c in "*?["):

        def _wildcard(item: dict[str, Any]) -> bool:
            _full: str = item["dataset"].lower()
            return fnmatch.fnmatchcase(_full, _pattern) or fnmatch.fnmatchcase(_full.partition(".")[2], _pattern)

        return _wildcard

    _words: list[str] = _pattern.split()

    def _keywords(item: dict[str, Any]) -> bool:
        _text: str = f"{item['dataset']} {item.get('description', '')}".lower()
        return all(_w in _text for _w in _words)

    return _keywords


def _partition_range(partitions: list[dict[str, str]]) -> dict[str, list[str]]:
    _keys: set[str] = set()
    for _p in partitions:
        _keys.update(_p)
    _res: dict[str, list[str]] = {}
    for _key in sorted(_keys):
        _values: list[str] = [_p[_key] for _p in partitions if _key in _p]
        _res[_key] = [min(_values), max(_values)]
    return _res


def _summarize_quality(item: dict[str, Any]) -> dict[str, Any]:
    # Can not return all quality details
    # only summarize key metrics
    _file: dict[str, Any] = item["assetfile"]
    _res: dict[str, Any] = {
        "partitions": _file["partitions"],
        "name": _file["name"],
    }
    _quality: dict[str, Any] | None = item["quality"]
    if _quality is None:
        _res["checked"] = False
        return _res

    _columns: list[dict[str, Any]] = _quality.get("columns", [])

    # Summarize null rates for columns with non-zero null rate
    _null_rate: dict[str, float] = {}
    for c in _columns:
        if c["null_rate"] > 0:
            _null_rate[c["name"]] = c["null_rate"]

    # Summarize constant columns for columns that are constant but not all null
    _constant_columns: list[str] = []
    for c in _columns:
        if c["is_constant"] and not c["is_all_null"]:
            _constant_columns.append(c["name"])

    # Summarize all-null columns for columns that are entirely null
    _all_null_columns: list[str] = []
    for c in _columns:
        if c["is_all_null"]:
            _all_null_columns.append(c["name"])

    _res.update(
        {
            "checked": True,
            "rows": _quality["height"],
            "complete_rows": _quality["complete_rows"],
            "duplicate_rows": _quality["duplicate_rows"],
            "null_rates": _null_rate,
            "constant_columns": _constant_columns,
            "all_null_columns": _all_null_columns,
        }
    )
    return _res


@dataclass(frozen=True)
class _Outcome:
    node: str
    value: Any = None
    error: Exception | None = None


def _node_entry(outcome: _Outcome, key: str, value: Callable[[Any], Any]) -> dict[str, Any]:
    # How a node shows in a tool answer: its name, whether it answered, then its payload or the reason
    _entry: dict[str, Any] = {"name": outcome.node, "reachable": outcome.error is None}
    if outcome.error is None:
        _entry[key] = value(outcome.value)
    else:
        _entry["error"] = _failure_reason(outcome.error)
    return _entry


class NodeRouter:
    """
    Picks the node of a call and asks all nodes at once for the tools that span them

    A node that fails is reported in its `_Outcome`, it never fails the others.

    """

    def __init__(
        self,
        clients: Mapping[str, NodeClient],
        log: LogStream,
        timeout: float = 10.0,
    ) -> None:
        if not clients:
            raise ValueError("at least one node client is required")
        self._clients: dict[str, NodeClient] = dict(clients)
        self._log = log
        self._timeout = timeout

    @property
    def names(self) -> list[str]:
        return list(self._clients)

    def get(self, node: str | None) -> tuple[str, NodeClient]:
        if node is None:
            if len(self._clients) == 1:
                return next(iter(self._clients.items()))
            _msg: str = f"several nodes are served, pass `node`, one of {self.names}"
            raise NodeBadRequestError(_msg)
        if node not in self._clients:
            _msg: str = f"unknown node {node!r}, one of {self.names}"
            raise NodeBadRequestError(_msg)
        return node, self._clients[node]

    def fan_out(
        self,
        func: Callable[[NodeClient], Any],
        node: str | None = None,
    ) -> list[_Outcome]:
        if node:
            _items: list[tuple[str, NodeClient]] = [self.get(node)]
        else:
            _items: list[tuple[str, NodeClient]] = list(self._clients.items())

        def _run(item: tuple[str, NodeClient]) -> _Outcome:
            _name, _client = item
            try:
                return _Outcome(_name, value=func(_client))
            except Exception as e:
                return _Outcome(_name, error=e)

        # Do not wait for a slow node past the timeout, its thread ends by itself at the client timeout
        _pool = ThreadPoolExecutor(max_workers=len(_items))
        _futures: dict[Future[_Outcome], str] = {_pool.submit(_run, _item): _item[0] for _item in _items}
        _done, _ = wait(_futures, timeout=self._timeout)
        _pool.shutdown(wait=False, cancel_futures=True)

        _res: list[_Outcome] = []
        for _future, _name in _futures.items():
            if _future in _done:
                _res.append(_future.result())
            else:
                _late = NodeUnavailableError(f"node {_name} did not answer in {self._timeout} seconds")
                _res.append(_Outcome(_name, error=_late))

        for _o in _res:
            if _o.error is not None and not isinstance(_o.error, _NOT_FOUND):
                self._log.warning(
                    f"node failed: {_o.node}",
                    metadata={"node": _o.node, "error": type(_o.error).__name__},
                )
        return _res

    def locate(
        self,
        what: str,
        probe: Callable[[NodeClient], Any],
        missing: type[Exception],
        node: str | None = None,
    ) -> tuple[str, NodeClient]:
        """
        Find the one node that holds `what` ("source 'x'" or "dataset 'x.y'") by asking all of them

        A single node or a named node needs no probing, the node answers for itself.

        """
        if node is not None or len(self._clients) == 1:
            return self.get(node)

        _found: list[str] = []
        _down: list[str] = []
        for _o in self.fan_out(probe):
            if _o.error is None:
                _found.append(_o.node)
            elif not isinstance(_o.error, _NOT_FOUND):
                _down.append(_o.node)

        if len(_found) == 1:
            return self.get(_found[0])
        if len(_found) > 1:
            raise NodeBadRequestError(f"{what} is on nodes {_found}, pass `node` to choose one")
        if _down:
            raise NodeBadRequestError(f"{what} was not found, nodes not answering: {_down}")
        raise missing(f"{what} not found on any node")

    def locate_source(
        self,
        source: str,
        node: str | None = None,
    ) -> tuple[str, NodeClient]:
        return self.locate(f"source '{source}'", lambda c: c.get_source(source), NodeSourceNotFoundError, node)

    def locate_dataset(
        self,
        source: str,
        name: str,
        node: str | None = None,
    ) -> tuple[str, NodeClient]:
        return self.locate(
            f"dataset '{source}.{name}'",
            lambda c: c.get_dataset(source, name),
            NodeDatasetNotFoundError,
            node,
        )


def build_server(
    clients: Mapping[str, NodeClient],
    log: LogStream,
    name: str = "fortress",
    fanout_timeout_seconds: float = 10.0,
    descriptions: Mapping[str, str] | None = None,
) -> MCPServer:
    """
    Build the MCP server whose tools answer from `clients`

    The tools are plain `def` functions, the SDK runs them in a worker thread so a slow node
    call does not block the event loop. `list_nodes`, `list_sources`, `list_datasets` and
    `search_datasets` ask every node at once, the other tools go to one node: the `node` argument,
    else the node that holds the dataset.

    Args:
    ----------
        clients (Mapping[str, NodeClient]):
            The nodes the tools talk to, by node name
        log (LogStream):
            Call trace: tool, arguments, elapsed time, rows and whether the result was truncated
        name (str):
            Server name announced to the MCP client
        fanout_timeout_seconds (float):
            How long a tool that asks every node waits for the slow ones
        descriptions (Mapping[str, str] | None):
            Description of each node by node name, shown by `list_nodes`

    """
    _server = MCPServer(name, instructions=_INSTRUCTIONS)
    _guard = MCPGuard(log)
    _router = NodeRouter(clients, log, fanout_timeout_seconds)
    _descriptions: dict[str, str] = dict(descriptions or {})

    def _gather(source: str | None, node: str | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        # Datasets of every asked node plus whether each node answered, a node without the source is skipped
        _outcomes: list[_Outcome] = _router.fan_out(lambda c: c.list_datasets(source), node)
        _datasets: list[dict[str, Any]] = []
        _nodes: list[dict[str, Any]] = []
        _missing: int = 0
        for _o in _outcomes:
            _entry: dict[str, Any] = {"name": _o.node, "reachable": True}
            if _o.error is None:
                for _d in _o.value:
                    _datasets.append(
                        {
                            "node": _o.node,
                            "dataset": _d["dataset"],
                            "description": _d["description"],
                            "frequency": _d["frequency"],
                            "partition_keys": _d["partitions"],
                        }
                    )
            elif isinstance(_o.error, NodeSourceNotFoundError):
                _missing += 1
            else:
                _entry["reachable"] = False
                _entry["error"] = _failure_reason(_o.error)
            _nodes.append(_entry)
        if _missing == len(_outcomes):
            raise NodeSourceNotFoundError(f"Source '{source}' not found on any node")
        return _datasets, _nodes

    @_server.tool(name="list_nodes", description=_LIST_NODES_DOC)
    def list_nodes(ctx: Context) -> list[dict[str, Any]]:
        def _call() -> list[dict[str, Any]]:
            _res: list[dict[str, Any]] = []
            for _o in _router.fan_out(lambda c: c.list_sources()):
                _entry = _node_entry(_o, "sources", lambda sources: [s["name"] for s in sources])
                _entry["description"] = _descriptions.get(_o.node, "")
                _res.append(_entry)
            return _res

        return _guard.run(
            tool="list_nodes",
            arguments={},
            func=_call,
            metrics=lambda r: {"nodes": len(r), "unreachable": sum(not n["reachable"] for n in r)},
            caller=_caller_of(ctx),
        )

    @_server.tool(name="list_sources", description=_LIST_SOURCES_DOC)
    def list_sources(ctx: Context, node: str | None = None) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _sources: list[dict[str, Any]] = []
            _nodes: list[dict[str, Any]] = []
            for _o in _router.fan_out(lambda c: c.list_sources(), node):
                _entry: dict[str, Any] = {"name": _o.node, "reachable": _o.error is None}
                if _o.error is None:
                    for _s in _o.value:
                        _sources.append(
                            {
                                "node": _o.node,
                                "source": _s["name"],
                                "description": _s.get("description", ""),
                                "provider": _s.get("provider", ""),
                                "country": _s.get("country", ""),
                                "dataset_count": len(_s.get("datasets", [])),
                            }
                        )
                else:
                    _entry["error"] = _failure_reason(_o.error)
                _nodes.append(_entry)
            return {"sources": _sources, "nodes": _nodes}

        return _guard.run(
            tool="list_sources",
            arguments={"node": node},
            func=_call,
            metrics=lambda r: {"sources": len(r["sources"])},
            caller=_caller_of(ctx),
        )

    @_server.tool(name="list_datasets", description=_LIST_DATASETS_DOC)
    def list_datasets(ctx: Context, source: str, node: str | None = None) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _datasets, _nodes = _gather(source, node)
            return {"datasets": _datasets, "nodes": _nodes}

        return _guard.run(
            tool="list_datasets",
            arguments={"source": source, "node": node},
            func=_call,
            metrics=lambda r: {"datasets": len(r["datasets"])},
            caller=_caller_of(ctx),
        )

    @_server.tool(name="search_datasets", description=_SEARCH_DATASETS_DOC)
    def search_datasets(
        ctx: Context,
        pattern: str,
        source: str | None = None,
        limit: int = _DEFAULT_SEARCH_LIMIT,
        node: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _match = _dataset_matcher(pattern)
            _limit: int = max(1, min(limit, _MAX_SEARCH_LIMIT))
            _datasets, _nodes = _gather(source, node)
            _found: list[dict[str, Any]] = [d for d in _datasets if _match(d)]
            return {
                "datasets": _found[:_limit],
                "total": len(_found),
                "truncated": len(_found) > _limit,
                "nodes": _nodes,
            }

        return _guard.run(
            tool="search_datasets",
            arguments={"pattern": pattern, "source": source, "limit": limit, "node": node},
            func=_call,
            metrics=lambda r: {"datasets": len(r["datasets"]), "total": r["total"]},
            caller=_caller_of(ctx),
        )

    @_server.tool(name="get_schema", description=_GET_SCHEMA_DOC)
    def get_schema(ctx: Context, dataset: str, node: str | None = None) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _source, _name = _split(dataset)
            _node, _client = _router.locate_dataset(_source, _name, node)
            _info = _client.get_dataset(_source, _name)
            _groups = _client.list_definitions(_source, _name)
            _definitions = []
            for _g in _groups:
                _definition = {
                    "columns": [
                        {
                            "name": c["name"],
                            "type": c["type"],
                            "description": c.get("description", ""),
                            "unit": c.get("unit", ""),
                        }
                        for c in _g["columns"]
                    ],
                    "partition_count": len(_g["partitions"]),
                    "partition_range": _partition_range(_g["partitions"]),
                }
                _definitions.append(_definition)

            _definitions.sort(
                key=lambda d: d["partition_count"],
                reverse=True,
            )
            return {
                "node": _node,
                "dataset": _info["dataset"],
                "description": _info["description"],
                "partition_keys": _info["partitions"],
                "definitions": _definitions,
            }

        return _guard.run(
            tool="get_schema",
            arguments={"dataset": dataset, "node": node},
            func=_call,
            caller=_caller_of(ctx),
        )

    @_server.tool(name="get_quality", description=_GET_QUALITY_DOC)
    def get_quality(
        ctx: Context,
        dataset: str,
        limit: int = _DEFAULT_QUALITY_LIMIT,
        node: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _source, _name = _split(dataset)
            _limit: int = max(1, min(limit, _MAX_QUALITY_LIMIT))
            _node, _client = _router.locate_dataset(_source, _name, node)
            _items = _client.list_qualities(_source, _name)
            _items.sort(key=lambda i: i["assetfile"].get("modified_at") or 0, reverse=True)
            return {
                "node": _node,
                "dataset": f"{_source}.{_name}",
                "total_files": len(_items),
                "files": [_summarize_quality(i) for i in _items[:_limit]],
            }

        return _guard.run(
            "get_quality",
            {"dataset": dataset, "limit": limit, "node": node},
            _call,
            caller=_caller_of(ctx),
        )

    @_server.tool(name="list_logs", description=_LIST_LOGS_DOC)
    def list_logs(
        ctx: Context,
        source: str,
        limit: int = _DEFAULT_LOG_LIMIT,
        node: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _limit: int = max(1, min(limit, _MAX_LOG_LIMIT))
            _node, _client = _router.locate_source(source, node)
            _logs = _client.list_logs(source, limit=_limit)
            return {
                "node": _node,
                "source": source,
                "logs": _logs,
            }

        return _guard.run(
            tool="list_logs",
            arguments={"source": source, "limit": limit, "node": node},
            func=_call,
            metrics=lambda r: {"logs": len(r["logs"])},
            caller=_caller_of(ctx),
        )

    @_server.tool(name="list_runs", description=_LIST_RUNS_DOC)
    def list_runs(
        ctx: Context,
        dataset: str,
        status: str | None = None,
        limit: int = _DEFAULT_RUN_LIMIT,
        node: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _source, _name = _split(dataset)
            _limit: int = max(1, min(limit, _MAX_RUN_LIMIT))
            _node, _client = _router.locate_dataset(_source, _name, node)
            _runs = _client.list_runs(_source, _name, status=status, limit=_limit)
            return {
                "node": _node,
                "dataset": f"{_source}.{_name}",
                "runs": _runs,
            }

        return _guard.run(
            tool="list_runs",
            arguments={"dataset": dataset, "status": status, "limit": limit, "node": node},
            func=_call,
            metrics=lambda r: {"runs": len(r["runs"])},
            caller=_caller_of(ctx),
        )

    @_server.tool(name="get_dataset_run", description=_GET_RUN_DOC)
    def get_dataset_run(
        ctx: Context,
        dataset: str,
        id: str,
        node: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            _source, _name = _split(dataset)
            _node, _client = _router.locate_dataset(_source, _name, node)
            _run = _client.get_dataset_run(_source, _name, id)
            return {
                "node": _node,
                "dataset": f"{_source}.{_name}",
                "run": _run,
            }

        return _guard.run(
            tool="get_dataset_run",
            arguments={"dataset": dataset, "id": id, "node": node},
            func=_call,
            caller=_caller_of(ctx),
        )

    @_server.tool(name="list_machine_snapshots", description=_LIST_MACHINE_SNAPSHOTS_DOC)
    def list_machine_snapshots(
        ctx: Context,
        hours: float | None = None,
        node: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            # `not > 0` also rejects NaN
            if hours is not None and not hours > 0:
                raise NodeBadRequestError("'hours' must be greater than 0")
            _outcomes = _router.fan_out(lambda c: c.list_machine_snapshots(hours), node)
            _nodes = [_node_entry(_o, "snapshots", lambda snapshots: snapshots) for _o in _outcomes]
            return {"nodes": _nodes}

        def _metrics(result: dict[str, Any]) -> dict[str, float]:
            _count: int = sum(len(n.get("snapshots", [])) for n in result["nodes"])
            return {"snapshots": _count}

        return _guard.run(
            tool="list_machine_snapshots",
            arguments={"hours": hours, "node": node},
            func=_call,
            metrics=_metrics,
            caller=_caller_of(ctx),
        )

    @_server.tool(name="query", description=_QUERY_DOC)
    def query(ctx: Context, sql: str, node: str | None = None) -> dict[str, Any]:
        _caller: str | None = _caller_of(ctx)

        def _call() -> dict[str, Any]:
            _node, _client = _router.get(node)
            _query: dict[str, Any] = _client.query(sql, caller=_caller).export()
            _query["node"] = _node
            return _query

        def _metrics(result: dict[str, Any]) -> dict[str, float]:
            return {
                "rows": len(result["rows"]),
                "truncated": float(bool(result["truncated"])),
            }

        return _guard.run(
            tool="query",
            arguments={"sql": sql, "node": node},
            func=_call,
            metrics=_metrics,
            caller=_caller,
        )

    return _server
