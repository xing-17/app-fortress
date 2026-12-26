from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, ClassVar

from pydantic_core import to_json
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from fortress_app.auth import NodeAuth, NodeAuthError
from fortress_app.dra import DRABusyError, DRAQueryError, DRAQueryTimeoutError, DRARejectedError
from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.service.service import NodeService


class _JsonResponse(Response):
    # Serialized by pydantic, so datetime and Decimal work and NaN becomes null
    media_type = "application/json"

    def render(
        self,
        content: Any,
    ) -> bytes:
        return to_json(
            content,
            inf_nan_mode="null",
            bytes_mode="base64",
        )


class _AuthGate:
    def __init__(
        self,
        app: ASGIApp,
        auth: NodeAuth,
        service: NodeService,
    ) -> None:
        self._app = app
        self._auth = auth
        self._service = service

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] == "lifespan" or scope.get("path") == "/health":
            await self._app(scope, receive, send)
            return
        _request: Request = Request(scope)
        try:
            _principal = self._auth.verify(
                _request.headers.get("authorization"),
                _request.headers.get("x-fortress-caller"),
            )
        except NodeAuthError as e:
            self._service.log.logger.warning(
                f"request rejected: {e.reason}",
                extra={"metadata": {"path": scope.get("path")}},
            )
            _response: Response = _JsonResponse(
                {"error": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await _response(scope, receive, send)
            return
        scope.setdefault("state", {})["principal"] = _principal
        await self._app(scope, receive, send)


class NodeHttp:
    """
    HTTP face of `NodeService`, a thin mapping with no logic of its own.

    Every route but `GET /health` needs `Authorization: Bearer <node secret>`, `X-Fortress-Caller` names the
    user, who gets its own query session and results.

    Routes:
    ----------
        GET  /health
        GET  /internal/status
        GET  /internal/datasets[?source=]
        GET  /internal/datasets/{vault}/{source}/{dataset}
        GET  /internal/datasets/{vault}/{source}/{dataset}/runs[?status=&limit=]
        GET  /internal/datasets/{vault}/{source}/{dataset}/runs/{run_id}
        POST /internal/query                  body {"sql": "SELECT ...", "page_rows": 500}
        GET  /internal/query/{query_id}[?cursor=&page_rows=]
        GET  /internal/tasks/{function}/logs[?since=&until=&limit=]
        GET  /internal/logs[?limit=]
        GET  /internal/machine/snapshots[?hours=]

    A query answers `{"state": "running", "query_id"}` when it outlasts the wait, or a page with `next_cursor`
    for the next one. `since` and `until` are ISO 8601 datetimes, without an offset they are UTC.

    Errors:
    ----------
        400 bad request or a rejected/failed query, 401 bad secret, 404 unknown, 408 query timeout,
        503 too many queries, 500 anything else with no detail.

    Args:
    ----------
        service (NodeService):
            The node.

    Methods:
    ----------
        build() -> ASGIApp:
            The application.

    """

    # ---------- Class variables ----------
    _max_body_bytes: ClassVar[int] = 1_000_000
    _status_codes: ClassVar[dict[type[Exception], int]] = {
        NodeBadRequestError: 400,
        NodeNotFoundError: 404,
        DRARejectedError: 400,
        DRAQueryError: 400,
        DRAQueryTimeoutError: 408,
        DRABusyError: 503,
    }

    # ---------- Instance variables ----------
    _service: NodeService

    def __init__(
        self,
        service: NodeService,
    ) -> None:
        self._service = service

    # ---------- Public methods ----------
    def build(self) -> ASGIApp:
        _dataset: str = "/internal/datasets/{vault}/{source}/{dataset}"
        _routes: list[Route] = [
            Route("/health", self._health),
            Route("/internal/status", self._status),
            Route("/internal/datasets", self._datasets),
            Route(_dataset, self._dataset),
            Route(f"{_dataset}/runs", self._runs),
            Route(f"{_dataset}/runs/{{run_id}}", self._run),
            Route("/internal/query", self._submit_query, methods=["POST"]),
            Route("/internal/query/{query_id}", self._fetch_query),
            Route("/internal/tasks/{function}/logs", self._task_logs),
            Route("/internal/logs", self._logs),
            Route("/internal/machine/snapshots", self._machine),
        ]
        _handlers: dict[type[Exception], Callable] = {_e: self._known_error for _e in self._status_codes}
        _handlers[Exception] = self._unknown_error
        _app: Starlette = Starlette(
            routes=_routes,
            exception_handlers=_handlers,
        )
        return _AuthGate(
            _app,
            NodeAuth(self._service.setting.secret.get_secret_value()),
            self._service,
        )

    # ---------- Private methods ----------
    def _known_error(
        self,
        request: Request,
        error: Exception,
    ) -> Response:
        _status: int = next(self._status_codes[_t] for _t in type(error).__mro__ if _t in self._status_codes)
        return _JsonResponse(
            {"error": type(error).__name__, "message": str(error)},
            status_code=_status,
        )

    def _unknown_error(
        self,
        request: Request,
        error: Exception,
    ) -> Response:
        self._service.log.logger.error(
            f"unhandled {type(error).__name__}: {request.method} {request.url.path}",
            extra={"metadata": {"message": str(error)[:1000]}},
            exc_info=error,
        )
        return _JsonResponse(
            {"error": "internal error"},
            status_code=500,
        )

    @staticmethod
    def _caller(
        request: Request,
    ) -> str:
        return request.state.principal.name

    @staticmethod
    def _number(
        request: Request,
        name: str,
        default: Any,
        kind: type = int,
    ) -> Any:
        _raw: str | None = request.query_params.get(name)
        if not _raw:
            return default
        try:
            return kind(_raw)
        except ValueError:
            raise NodeBadRequestError(f"{name!r} must be a number") from None

    @staticmethod
    def _time(
        request: Request,
        name: str,
    ) -> datetime | None:
        _raw: str | None = request.query_params.get(name)
        if not _raw:
            return None
        try:
            _value: datetime = datetime.fromisoformat(_raw)
        except ValueError:
            raise NodeBadRequestError(f"{name!r} must be an ISO 8601 datetime") from None
        return _value if _value.tzinfo else _value.replace(tzinfo=timezone.utc)

    def _health(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(self._service.health())

    def _status(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(self._service.status())

    def _datasets(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(self._service.datasets(request.query_params.get("source") or None))

    def _dataset(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(
            self._service.dataset(
                request.path_params["vault"],
                request.path_params["source"],
                request.path_params["dataset"],
            )
        )

    def _runs(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(
            self._service.runs(
                request.path_params["vault"],
                request.path_params["source"],
                request.path_params["dataset"],
                request.query_params.get("status") or None,
                self._number(request, "limit", 20),
            )
        )

    def _run(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(
            self._service.run(
                request.path_params["vault"],
                request.path_params["source"],
                request.path_params["dataset"],
                request.path_params["run_id"],
            )
        )

    async def _submit_query(
        self,
        request: Request,
    ) -> Response:
        _length: str = request.headers.get("content-length", "0")
        if _length.isdigit() and int(_length) > self._max_body_bytes:
            return _JsonResponse({"error": "request too large"}, status_code=413)
        _body: bytes = await request.body()
        if len(_body) > self._max_body_bytes:
            return _JsonResponse({"error": "request too large"}, status_code=413)
        try:
            _payload: Any = await request.json()
        except ValueError:
            raise NodeBadRequestError("body must be JSON") from None
        if not isinstance(_payload, dict):
            raise NodeBadRequestError('body must be {"sql": "<one SELECT statement>"}')
        _page_rows: Any = _payload.get("page_rows")
        if _page_rows is not None and not isinstance(_page_rows, int):
            raise NodeBadRequestError("'page_rows' must be an integer")
        _result: dict[str, Any] = await run_in_threadpool(
            self._service.submit_query,
            self._caller(request),
            _payload.get("sql"),
            _page_rows,
        )
        return _JsonResponse(_result)

    def _fetch_query(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(
            self._service.fetch_query(
                self._caller(request),
                request.path_params["query_id"],
                self._number(request, "cursor", 0),
                self._number(request, "page_rows", None),
            )
        )

    def _task_logs(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(
            self._service.task_logs(
                request.path_params["function"],
                self._time(request, "since"),
                self._time(request, "until"),
                self._number(request, "limit", 200),
            )
        )

    def _logs(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(self._service.logs(self._number(request, "limit", 200)))

    def _machine(
        self,
        request: Request,
    ) -> Response:
        return _JsonResponse(self._service.machine_snapshots(self._number(request, "hours", None, float)))
