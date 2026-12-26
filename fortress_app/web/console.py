from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from starlette.types import ASGIApp

from fortress_app.auth import AccessAuth, WebGate
from fortress_app.dra import DRABusyError, DRAError, DRAQueryTimeoutError
from fortress_app.errors import (
    NodeBadRequestError,
    NodeError,
    NodeNotFoundError,
    PeerUnauthorizedError,
    PeerUnavailableError,
)
from fortress_app.mirror import MirrorBoard
from fortress_app.portal import NodeView, Portal
from fortress_app.web.chart import MachineChart
from fortress_app.web.shape import Shape


class WebConsole:
    """
    Three pages over the portal: today, data and nodes. Server rendered, the page only calls back to query.

    Routes:
    ----------
        GET  /                                         what needs a person, tasks, next runs, node health
        GET  /data[?q=&node=]                          datasets of every node
        GET  /data/{node}/{vault}/{source}/{dataset}           columns, quality, runs, query
        GET  /data/{node}/{vault}/{source}/{dataset}/runs/{id} one run with events and files
        GET  /nodes                                    every node
        GET  /nodes/{node}[?vault=&hours=]             vaults, machine curves and log
        GET  /nodes/{node}/tasks/{function}            function log
        POST /api/query                                body {"sql", "node"?}
        GET  /api/query/{query_id}?node=&cursor=       next page
        POST /api/mirrors/{vault}                      sync a mirror of this node

    Args:
    ----------
        portal (Portal):
            What the pages show.
        logger (logging.Logger):
            Where errors and queries are reported.
        display_timezone (str):
            IANA timezone of every time on the pages.
        mirrors (MirrorBoard | None):
            Mirrors of the node serving the console, shown on its node page.

    Methods:
    ----------
        app(access, public_hosts=None) -> ASGIApp:
            The application behind `WebGate`.

    """

    # ---------- Class variables ----------
    _root: ClassVar[Path] = Path(__file__).parent
    _page_rows: ClassVar[int] = 500
    _run_limit: ClassVar[int] = 30
    _log_limit: ClassVar[int] = 200
    _max_body_bytes: ClassVar[int] = 1_000_000
    _status_codes: ClassVar[dict[type[Exception], int]] = {
        NodeBadRequestError: 400,
        NodeNotFoundError: 404,
        PeerUnavailableError: 502,
        PeerUnauthorizedError: 502,
        NodeError: 400,
        DRAQueryTimeoutError: 408,
        DRABusyError: 503,
        DRAError: 400,
    }

    # ---------- Instance variables ----------
    _portal: Portal
    _logger: logging.Logger
    _zone: ZoneInfo
    _templates: Jinja2Templates
    _mirrors: MirrorBoard | None

    def __init__(
        self,
        portal: Portal,
        logger: logging.Logger,
        display_timezone: str = "UTC",
        mirrors: MirrorBoard | None = None,
    ) -> None:
        self._portal = portal
        self._mirrors = mirrors
        self._logger = logger
        self._zone = ZoneInfo(display_timezone)
        self._templates = Jinja2Templates(directory=str(self._root / "templates"))
        # Without a new URL a browser keeps using the stylesheet of the previous version
        self._templates.env.globals["assets"] = hashlib.sha256(
            b"".join((self._root / "static" / _name).read_bytes() for _name in ("app.css", "app.js"))
        ).hexdigest()[:12]
        self._templates.env.filters.update(
            local=lambda _v: Shape.local_text(_v, self._zone),
            days_ago=lambda _v: Shape.days_ago(_v, self._zone),
            size=Shape.size,
            num=Shape.count,
        )

    # ---------- Public methods ----------
    def app(
        self,
        access: AccessAuth | None,
        public_hosts: list[str] | None = None,
    ) -> ASGIApp:
        _dataset: str = "/data/{node}/{vault}/{source}/{dataset}"
        _handlers: dict[Any, Any] = {_e: self._known_error for _e in self._status_codes}
        _handlers[HTTPException] = self._http_error
        _handlers[Exception] = self._unknown_error
        _app: Starlette = Starlette(
            routes=[
                Route("/", self.today),
                Route("/data", self.data),
                Route(_dataset, self.dataset),
                Route(f"{_dataset}/runs/{{run_id}}", self.run),
                Route("/nodes", self.nodes),
                Route("/nodes/{node}", self.node),
                Route("/nodes/{node}/tasks/{function}", self.task_logs),
                Route("/api/query", self.submit_query, methods=["POST"]),
                Route("/api/query/{query_id}", self.fetch_query),
                Route("/api/mirrors/{vault}", self.sync_mirror, methods=["POST"]),
                Mount("/static", StaticFiles(directory=str(self._root / "static")), name="static"),
            ],
            exception_handlers=_handlers,
        )
        return WebGate(
            _app,
            access,
            self._logger,
            public_hosts,
        )

    # ---------- Pages ----------
    def today(
        self,
        request: Request,
    ) -> Response:
        return self._render(
            request,
            "today.html",
            page="today",
            today=self._portal.today(),
            refresh=60,
        )

    def data(
        self,
        request: Request,
    ) -> Response:
        _query: str = request.query_params.get("q", "")
        _node: str | None = request.query_params.get("node") or None
        return self._render(
            request,
            "data.html",
            page="data",
            q=_query,
            node=_node,
            found=self._portal.search_datasets(_query, None, _node, limit=1000),
            mirrored={
                (_view.name, _vault["name"])
                for _view in self._portal.fleet.views()
                for _vault in _view.vaults
                if _vault["kind"] == "mirror"
            },
        )

    def dataset(
        self,
        request: Request,
    ) -> Response:
        _node: str = request.path_params["node"]
        _name: str = self._dataset_name(request)
        _info: dict[str, Any] = self._portal.describe_dataset(_name, _node)
        _runs: list[dict[str, Any]] = []
        _note: str = ""
        try:
            _runs = self._portal.list_runs(_name, _node, limit=self._run_limit)["runs"]
        except (PeerUnavailableError, PeerUnauthorizedError) as e:
            _note = str(e)
        return self._render(
            request,
            "dataset.html",
            page="data",
            node=_node,
            info=_info,
            runs=_runs,
            note=_note,
        )

    def run(
        self,
        request: Request,
    ) -> Response:
        _node: str = request.path_params["node"]
        _name: str = self._dataset_name(request)
        _result: dict[str, Any] = self._portal.get_run(_name, request.path_params["run_id"], _node)
        return self._render(
            request,
            "run.html",
            page="data",
            node=_node,
            dataset=_name,
            run=_result["run"],
        )

    def nodes(
        self,
        request: Request,
    ) -> Response:
        return self._render(
            request,
            "nodes.html",
            page="nodes",
            nodes=self._portal.list_nodes(),
            refresh=60,
        )

    def node(
        self,
        request: Request,
    ) -> Response:
        _view: NodeView = self._portal.fleet.view(request.path_params["node"])
        _raw: str = request.query_params.get("hours", "")
        _hours: int = int(_raw) if _raw.isdigit() and int(_raw) in MachineChart.hours else MachineChart.default_hours
        _peer = self._portal.fleet.peer(_view.name)
        _machine: dict[str, Any] | None = None
        _events: list[dict[str, Any]] = []
        _note: str = ""
        try:
            _machine = MachineChart.view(_peer.machine_snapshots(_hours), self._zone)
            # A terminal reads oldest first
            _events = list(reversed(_peer.logs(self._log_limit)))
        except (PeerUnavailableError, PeerUnauthorizedError) as e:
            _note = str(e)
        _mirrors: list[dict[str, Any]] = []
        if self._mirrors is not None and self._mirrors.node == _view.name:
            _mirrors = self._mirrors.list()
        _vaults: list[dict[str, Any]] = self._vault_cards(_view, _mirrors)
        _selected: str = request.query_params.get("vault", "")
        _vault: dict[str, Any] | None = next(
            (_v for _v in _vaults if _v["name"] == _selected),
            _vaults[0] if _vaults else None,
        )
        return self._render(
            request,
            "node.html",
            page="nodes",
            node=_view.name,
            view=_view,
            machine=_machine,
            events=_events,
            hours=_hours,
            ranges=MachineChart.hours,
            note=_note,
            vaults=_vaults,
            vault=_vault,
            refresh=5 if any(_m["running"] for _m in _mirrors) else 60,
        )

    def task_logs(
        self,
        request: Request,
    ) -> Response:
        _node: str = request.path_params["node"]
        _function: str = request.path_params["function"]
        return self._render(
            request,
            "task.html",
            page="nodes",
            node=_node,
            function=_function,
            events=self._portal.fleet.peer(_node).task_logs(_function, limit=self._log_limit),
        )

    # ---------- Query ----------
    async def submit_query(
        self,
        request: Request,
    ) -> Response:
        _body: Any = await self._json_body(request)
        if not isinstance(_body, dict) or not isinstance(_body.get("sql"), str):
            raise NodeBadRequestError("'sql' must be a string")
        _result: dict[str, Any] = await run_in_threadpool(
            self._portal.query,
            request.state.principal.name,
            _body["sql"],
            _body.get("node") or None,
            None,
            0,
            self._page_rows,
        )
        self._logger.info(
            "query from web",
            extra={"metadata": {"user": request.state.principal.name, "sql": _body["sql"][:500]}},
        )
        return JSONResponse(_result)

    def fetch_query(
        self,
        request: Request,
    ) -> Response:
        _cursor: str = request.query_params.get("cursor", "0")
        if not _cursor.isdigit():
            raise NodeBadRequestError("'cursor' must be a number")
        return JSONResponse(
            self._portal.query(
                request.state.principal.name,
                node=request.query_params.get("node") or None,
                query_id=request.path_params["query_id"],
                cursor=int(_cursor),
                page_rows=self._page_rows,
            )
        )

    # ---------- Mirrors ----------
    async def sync_mirror(
        self,
        request: Request,
    ) -> Response:
        if self._mirrors is None:
            raise NodeNotFoundError("this node has no mirrors")
        _vault: str = request.path_params["vault"]
        await run_in_threadpool(self._mirrors.sync, _vault)
        self._logger.info(
            "mirror sync from web",
            extra={"metadata": {"user": request.state.principal.name, "vault": _vault}},
        )
        return JSONResponse({"status": "running"}, status_code=202)

    # ---------- Private methods ----------
    @staticmethod
    def _vault_cards(
        view: NodeView,
        mirrors: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        _syncs: dict[str, dict[str, Any]] = {_m["vault"]: _m for _m in mirrors}
        _cards: list[dict[str, Any]] = []
        for _vault in view.vaults:
            _sources: list[dict[str, Any]] = [_s for _s in view.sources if _s["vault"] == _vault["name"]]
            _cards.append(
                {
                    **_vault,
                    "sources": _sources,
                    "failed": sum(len(_s.get("failed", [])) for _s in _sources),
                    "sync": _syncs.get(_vault["name"]),
                }
            )
        return _cards

    @staticmethod
    def _dataset_name(request: Request) -> str:
        return ".".join(request.path_params[_k] for _k in ("vault", "source", "dataset"))

    async def _json_body(
        self,
        request: Request,
    ) -> Any:
        _raw: bytes = await request.body()
        if len(_raw) > self._max_body_bytes:
            raise NodeBadRequestError("request body is too large")
        try:
            return json.loads(_raw)
        except ValueError:
            raise NodeBadRequestError("body must be JSON") from None

    def _render(
        self,
        request: Request,
        name: str,
        status: int = 200,
        **context: Any,
    ) -> Response:
        _principal: Any = request.scope.get("state", {}).get("principal")
        return self._templates.TemplateResponse(
            request=request,
            name=name,
            context={
                "user": _principal.name if _principal else None,
                "node_names": self._portal.fleet.names,
                "page": None,
                "node": None,
                "refresh": 0,
                **context,
            },
            status_code=status,
        )

    def _answer(
        self,
        request: Request,
        status: int,
        message: str,
    ) -> Response:
        if request.url.path.startswith("/api/"):
            return JSONResponse({"message": message}, status_code=status)
        return self._render(
            request,
            "error.html",
            status=status,
            status_code=status,
            message=message,
        )

    def _known_error(
        self,
        request: Request,
        error: Exception,
    ) -> Response:
        _status: int = next(self._status_codes[_t] for _t in type(error).__mro__ if _t in self._status_codes)
        return self._answer(request, _status, str(error))

    def _http_error(
        self,
        request: Request,
        error: Exception,
    ) -> Response:
        _status: int = error.status_code if isinstance(error, HTTPException) else 500
        return self._answer(request, _status, "Not found" if _status == 404 else "Request refused")

    def _unknown_error(
        self,
        request: Request,
        error: Exception,
    ) -> Response:
        self._logger.error(
            f"unhandled {type(error).__name__}: {request.method} {request.url.path}",
            extra={"metadata": {"message": str(error)[:1000]}},
            exc_info=error,
        )
        return self._answer(request, 500, "Internal error")
