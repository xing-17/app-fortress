from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from app.internal.util.clock import IClock
from app.service._common.auth import Principal, TokenAuth
from app.service._common.http import BearerAuthMiddleware, JsonResponse
from app.service.node.dra import (
    DRAError,
)
from app.service.node.service.errors import (
    CALLER_ERRORS,
    NodeBadRequestError,
)
from app.service.node.service.service import NodeService

_MAX_BODY_BYTES = 1_000_000

_STATUS = CALLER_ERRORS


class NodeHttp:
    """
    HTTP face of `NodeService`, a thin mapping with no logic of its own

    Every route except `GET /health` needs a bearer token. Catalog routes are plain `def`
    endpoints so Starlette runs them in its thread pool; `POST /internal/query` and
    `POST .../runs` have to read the body and hand the blocking call to the pool themselves.

    Routes:
    ----------
        GET  /health
        GET  /internal/sources
        GET  /internal/sources/{source}
        GET  /internal/sources/{source}/logs[?limit=]
        GET  /internal/logs[?limit=]
        GET  /internal/system/logs[?limit=]
        GET  /internal/datasets[?source=]
        GET  /internal/datasets/{source}/{dataset}
        GET  /internal/datasets/{source}/{dataset}/assetfiles[?since=&until=]
        GET  /internal/datasets/{source}/{dataset}/qualities[?since=&until=]
        GET  /internal/datasets/{source}/{dataset}/assetfiles/page?limit=[&offset=]
        GET  /internal/datasets/{source}/{dataset}/qualities/page?limit=[&offset=]
        GET  /internal/datasets/{source}/{dataset}/definitions
        GET  /internal/datasets/{source}/{dataset}/runs[?status=&limit=]
        POST /internal/datasets/{source}/{dataset}/runs  body {"params": {...}} or empty
        GET  /internal/datasets/{source}/{dataset}/runs/{id}
        GET  /internal/machine/snapshots[?hours=]
        POST /internal/query            body {"sql": "SELECT ..."}

    `since` and `until` are epoch seconds (`modified_at` of an assetfile, the start of the run that wrote it)
    or an ISO 8601 datetime, a datetime without an offset is read as UTC. `hours` is a number above 0, the
    machine snapshots of that many past hours, all of them when absent. `status` is one of
    running, success, failed; `limit` is an integer of at least 1, the newest runs come first.
    `POST .../runs` starts a run in the background and answers `202` with its running record,
    poll `GET .../runs/{id}` until the status is success or failed.

    Errors:
    ----------
        401: missing or invalid token, same body for every cause
        400: malformed request, DRARejectedError, DRAQueryError
        404: unknown source, dataset or run
        408: DRAQueryTimeoutError
        503: DRABusyError (every session is running a query), NodeBusyError (a run limit is reached
             or the dataset is already running, retry later)
        500: anything else, the body carries no detail

    Args:
    ----------
        service (NodeService):
            Running node service
        auth (TokenAuth):
            Token verifier

    Methods:
    ----------
        build() -> Starlette:
            The ASGI application

    """

    def __init__(
        self,
        service: NodeService,
        auth: TokenAuth,
    ) -> None:
        self._service = service
        self._auth = auth

    def build(self) -> Starlette:
        _prefix = "/internal"
        _dataset = f"{_prefix}/datasets/{{source}}/{{dataset}}"
        _routes = [
            Route("/health", self._health, methods=["GET"]),
            Route(f"{_prefix}/sources", self._list_sources, methods=["GET"]),
            Route(f"{_prefix}/sources/{{source}}", self._get_source, methods=["GET"]),
            Route(f"{_prefix}/sources/{{source}}/logs", self._list_logs, methods=["GET"]),
            Route(f"{_prefix}/logs", self._list_node_logs, methods=["GET"]),
            Route(f"{_prefix}/system/logs", self._list_system_logs, methods=["GET"]),
            Route(f"{_prefix}/datasets", self._list_datasets, methods=["GET"]),
            Route(_dataset, self._get_dataset, methods=["GET"]),
            Route(f"{_dataset}/assetfiles", self._windowed("list_assetfiles"), methods=["GET"]),
            Route(f"{_dataset}/qualities", self._windowed("list_qualities"), methods=["GET"]),
            Route(f"{_dataset}/assetfiles/page", self._paged("page_assetfiles"), methods=["GET"]),
            Route(f"{_dataset}/qualities/page", self._paged("page_qualities"), methods=["GET"]),
            Route(f"{_dataset}/definitions", self._list_definitions, methods=["GET"]),
            Route(f"{_dataset}/runs", self._list_runs, methods=["GET"]),
            Route(f"{_dataset}/runs", self._submit_dataset_run, methods=["POST"]),
            Route(f"{_dataset}/runs/{{id}}", self._get_dataset_run, methods=["GET"]),
            Route(f"{_prefix}/machine/snapshots", self._list_machine_snapshots, methods=["GET"]),
            Route(f"{_prefix}/query", self._query, methods=["POST"]),
        ]
        _handlers: dict[Any, Any] = {_exc: self._handle_known_error for _exc in _STATUS}
        _handlers[DRAError] = self._handle_unexpected_error
        _handlers[Exception] = self._handle_unexpected_error
        _middleware = [
            Middleware(
                BearerAuthMiddleware,
                auth=self._auth,
                log=self._service.log,
            ),
        ]
        return Starlette(
            routes=_routes,
            middleware=_middleware,
            exception_handlers=_handlers,
        )

    # --------------------------------------------------
    # Errors
    # --------------------------------------------------

    def _handle_known_error(
        self,
        request: Request,
        exc: Exception,
    ) -> Response:
        _status: int = 500
        for _type in type(exc).__mro__:
            if _type in _STATUS:
                _status = _STATUS[_type]
                break

        return JsonResponse(
            {
                "error": type(exc).__name__,
                "message": str(exc),
            },
            status_code=_status,
        )

    def _handle_unexpected_error(
        self,
        request: Request,
        exc: Exception,
    ) -> Response:
        # The service does not log what is not a DRAError in `query`, so it is logged here
        self._service.log.error(
            f"unhandled {type(exc).__name__}: {request.method} {request.url.path}",
            metadata={
                "caller": self._caller(request),
                "error": type(exc).__name__,
            },
        )
        return JsonResponse(
            {"error": "internal error"},
            status_code=500,
        )

    # --------------------------------------------------
    # Helpers
    # --------------------------------------------------

    @staticmethod
    def _caller(request: Request) -> str:
        _principal: Principal | None = request.scope.get("state", {}).get("principal")
        return _principal.name if _principal is not None else "-"

    @staticmethod
    def _time(
        request: Request,
        name: str,
    ) -> datetime | float | None:
        _raw: str | None = request.query_params.get(name)
        if not _raw:
            return None
        try:
            return float(_raw)
        except ValueError:
            pass
        try:
            return IClock.from_iso(_raw)
        except ValueError:
            raise NodeBadRequestError(f"'{name}' must be epoch seconds or an ISO 8601 datetime") from None

    @staticmethod
    def _limit(request: Request) -> int | None:
        _raw: str | None = request.query_params.get("limit")
        if not _raw:
            return None
        try:
            return int(_raw)
        except ValueError:
            raise NodeBadRequestError("'limit' must be an integer") from None

    def _window(
        self,
        request: Request,
    ) -> dict[str, datetime | float | None]:
        return {
            "since": self._time(request, "since"),
            "until": self._time(request, "until"),
        }

    # --------------------------------------------------
    # Endpoints
    # --------------------------------------------------

    def _health(self, request: Request) -> Response:
        _res: dict = self._service.health()
        _status: int = 200 if self._service.is_running else 503
        return JsonResponse(_res, status_code=_status)

    def _list_sources(self, request: Request) -> Response:
        _res: list[dict[str, Any]] = self._service.list_sources()
        return JsonResponse(_res)

    def _get_source(self, request: Request) -> Response:
        _source: str = request.path_params["source"]
        _res: dict = self._service.get_source(_source)
        return JsonResponse(_res)

    def _list_logs(self, request: Request) -> Response:
        _source: str = request.path_params["source"]
        _limit: int | None = self._limit(request)
        _res: list[dict[str, Any]] = self._service.list_logs(_source, _limit)
        return JsonResponse(_res)

    def _list_node_logs(self, request: Request) -> Response:
        _res: list[dict[str, Any]] = self._service.list_node_logs(self._limit(request))
        return JsonResponse(_res)

    def _list_system_logs(self, request: Request) -> Response:
        _res: list[dict[str, Any]] = self._service.list_system_logs(self._limit(request))
        return JsonResponse(_res)

    def _list_datasets(self, request: Request) -> Response:
        _source: str | None = request.query_params.get("source")
        _res: list[dict[str, Any]] = self._service.list_datasets(_source)
        return JsonResponse(_res)

    def _get_dataset(self, request: Request) -> Response:
        _source: str = request.path_params["source"]
        _dataset: str = request.path_params["dataset"]
        _res: dict = self._service.get_dataset(_source, _dataset)
        return JsonResponse(_res)

    def _windowed(self, method: str) -> Callable[[Request], Response]:
        # Assetfiles and qualities are asked the same way: a dataset and a window
        def _handler(request: Request) -> Response:
            _res = getattr(self._service, method)(
                source=request.path_params["source"],
                dataset=request.path_params["dataset"],
                **self._window(request),
            )
            return JsonResponse(_res)

        return _handler

    def _paged(self, method: str) -> Callable[[Request], Response]:
        def _handler(request: Request) -> Response:
            _limit: int | None = self._limit(request)
            if _limit is None:
                raise NodeBadRequestError("'limit' is required")
            _offset: int = 0
            _raw: str | None = request.query_params.get("offset")
            if _raw:
                try:
                    _offset = int(_raw)
                except ValueError:
                    raise NodeBadRequestError("'offset' must be an integer") from None
            _res = getattr(self._service, method)(
                source=request.path_params["source"],
                dataset=request.path_params["dataset"],
                limit=_limit,
                offset=_offset,
            )
            return JsonResponse(_res)

        return _handler

    def _list_definitions(self, request: Request) -> Response:
        _res = self._service.list_definitions(
            source=request.path_params["source"],
            dataset=request.path_params["dataset"],
        )
        return JsonResponse(_res)

    def _list_runs(self, request: Request) -> Response:
        _source: str = request.path_params["source"]
        _dataset: str = request.path_params["dataset"]
        _status: str | None = request.query_params.get("status") or None
        _limit: int | None = self._limit(request)
        _res = self._service.list_runs(
            source=_source,
            dataset=_dataset,
            status=_status,
            limit=_limit,
        )
        return JsonResponse(_res)

    def _get_dataset_run(self, request: Request) -> Response:
        _res = self._service.get_dataset_run(
            source=request.path_params["source"],
            dataset=request.path_params["dataset"],
            id=request.path_params["id"],
        )
        return JsonResponse(_res)

    async def _submit_dataset_run(self, request: Request) -> Response:
        _body: bytes | None = await self._read_body(request)
        if _body is None:
            return JsonResponse({"error": "request too large"}, status_code=413)

        # An empty body is a run without params
        _params: Any = None
        if _body.strip():
            try:
                _payload: Any = json.loads(_body)
            except ValueError:
                raise NodeBadRequestError("body must be JSON") from None
            if not isinstance(_payload, dict):
                raise NodeBadRequestError('body must be {"params": {...}}')
            _params = _payload.get("params")

        _res = await run_in_threadpool(
            self._service.submit_dataset_run,
            request.path_params["source"],
            request.path_params["dataset"],
            _params,
        )
        return JsonResponse(_res, status_code=202)

    def _list_machine_snapshots(self, request: Request) -> Response:
        _raw: str | None = request.query_params.get("hours")
        _hours: float | None = None
        if _raw:
            try:
                _hours = float(_raw)
            except ValueError:
                raise NodeBadRequestError("'hours' must be a number") from None
        _res = self._service.list_machine_snapshots(_hours)
        return JsonResponse(_res)

    @staticmethod
    async def _read_body(request: Request) -> bytes | None:
        # None when the body is over the limit
        _length: str | None = request.headers.get("content-length")
        if _length is not None and _length.isdigit() and int(_length) > _MAX_BODY_BYTES:
            return None

        _body: bytes = await request.body()
        if len(_body) > _MAX_BODY_BYTES:
            return None
        return _body

    async def _query(self, request: Request) -> Response:
        if await self._read_body(request) is None:
            return JsonResponse({"error": "request too large"}, status_code=413)

        try:
            _payload = await request.json()
        except ValueError:
            raise NodeBadRequestError("body must be JSON") from None

        _sql = _payload.get("sql") if isinstance(_payload, dict) else None
        if not isinstance(_sql, str) or not _sql.strip():
            raise NodeBadRequestError('body must be {"sql": "<one SELECT statement>"}')

        _principal: Principal = request.state.principal
        _res = await run_in_threadpool(self._service.query, _principal, _sql)
        return JsonResponse(_res)


def create_app(
    service: NodeService,
    auth: TokenAuth,
) -> Starlette:
    return NodeHttp(service, auth).build()


def serve(
    service: NodeService,
    auth: TokenAuth,
    host: str | None = None,
    port: int | None = None,
) -> None:
    """
    Start the service, serve until interrupted, stop the service

    Host and port default to the node setting.

    """
    _setting = service.setting
    _app: Starlette = create_app(service, auth)
    service.start()
    try:
        uvicorn.run(
            _app,
            host=host or _setting.host,
            port=port or _setting.port,
            ssl_certfile=_setting.tls_certfile,
            ssl_keyfile=_setting.tls_keyfile,
            log_level="info",
        )
    finally:
        service.stop()
