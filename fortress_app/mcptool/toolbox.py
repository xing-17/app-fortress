from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, ClassVar

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp

from fortress_app.auth import AccessAuth, AccessGate
from fortress_app.dra import DRAError
from fortress_app.errors import NodeBadRequestError, NodeError
from fortress_app.mcptool.instructions import INSTRUCTIONS, TOOLS
from fortress_app.portal import Portal


class McpToolbox:
    """
    The MCP face of the portal: seven tools, each answered by `Portal`, logged with its caller.

    Errors meant for the caller pass through with their message, anything else is "internal error" and only its
    type is logged.

    Args:
    ----------
        portal (Portal):
            What the tools answer from.
        logger (logging.Logger):
            Call log.

    Methods:
    ----------
        server() -> MCPServer:
            The server with the tools.
        app(access, public_hosts=None, host="127.0.0.1") -> ASGIApp:
            Streamable HTTP application behind Access, served at `/`.

    """

    # ---------- Class variables ----------
    _max_results: ClassVar[int] = 100
    _local_hosts: ClassVar[tuple[str, ...]] = ("127.0.0.1:*", "localhost:*", "[::1]:*")

    # ---------- Instance variables ----------
    _portal: Portal
    _logger: logging.Logger

    def __init__(
        self,
        portal: Portal,
        logger: logging.Logger,
    ) -> None:
        self._portal = portal
        self._logger = logger

    # ---------- Public methods ----------
    def server(self) -> MCPServer:
        _server: MCPServer = MCPServer(
            "fortress",
            instructions=INSTRUCTIONS,
        )
        for _name, _description in TOOLS.items():
            _server.add_tool(
                getattr(self, _name),
                name=_name,
                description=_description,
            )
        return _server

    def app(
        self,
        access: AccessAuth,
        public_hosts: list[str] | None = None,
        host: str = "127.0.0.1",
    ) -> ASGIApp:
        _public: list[str] = list(public_hosts or [])
        _security: TransportSecuritySettings = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[*self._local_hosts, *_public],
            allowed_origins=[*(f"http://{_h}" for _h in self._local_hosts), *(f"https://{_h}" for _h in _public)],
        )
        _app = self.server().streamable_http_app(
            host=host,
            streamable_http_path="/",
            transport_security=_security,
            # Stateless with JSON answers, ChatGPT loses sessions otherwise
            stateless_http=True,
            json_response=True,
        )
        return AccessGate(
            _app,
            access,
            self._logger,
        )

    # ---------- Tools ----------
    def list_nodes(
        self,
        ctx: Context,
    ) -> list[dict[str, Any]]:
        return self._run(ctx, "list_nodes", {}, self._portal.list_nodes)

    def today(
        self,
        ctx: Context,
    ) -> dict[str, Any]:
        return self._run(ctx, "today", {}, self._portal.today)

    def search_datasets(
        self,
        ctx: Context,
        pattern: str = "",
        source: str | None = None,
        node: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        return self._run(
            ctx,
            "search_datasets",
            {"pattern": pattern, "source": source, "node": node, "limit": limit},
            lambda: self._portal.search_datasets(pattern, source, node, self._capped(limit)),
        )

    def describe_dataset(
        self,
        ctx: Context,
        dataset: str,
        node: str | None = None,
    ) -> dict[str, Any]:
        return self._run(
            ctx,
            "describe_dataset",
            {"dataset": dataset, "node": node},
            lambda: self._portal.describe_dataset(dataset, node),
        )

    def query(
        self,
        ctx: Context,
        sql: str | None = None,
        node: str | None = None,
        query_id: str | None = None,
        cursor: int = 0,
        page_rows: int = 100,
    ) -> dict[str, Any]:
        _caller: str = self._caller(ctx)
        return self._run(
            ctx,
            "query",
            {"sql": sql, "node": node, "query_id": query_id, "cursor": cursor, "page_rows": page_rows},
            lambda: self._portal.query(_caller, sql, node, query_id, cursor, page_rows),
        )

    def list_runs(
        self,
        ctx: Context,
        dataset: str,
        node: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        return self._run(
            ctx,
            "list_runs",
            {"dataset": dataset, "node": node, "status": status, "limit": limit},
            lambda: self._portal.list_runs(dataset, node, status, self._capped(limit)),
        )

    def get_run(
        self,
        ctx: Context,
        dataset: str,
        run_id: str,
        node: str | None = None,
    ) -> dict[str, Any]:
        return self._run(
            ctx,
            "get_run",
            {"dataset": dataset, "run_id": run_id, "node": node},
            lambda: self._portal.get_run(dataset, run_id, node),
        )

    # ---------- Private methods ----------
    def _capped(
        self,
        limit: int,
    ) -> int:
        if limit < 1:
            raise NodeBadRequestError("limit must be at least 1")
        return min(limit, self._max_results)

    @staticmethod
    def _caller(
        ctx: Context,
    ) -> str:
        # No HTTP request means an in-process client
        _request: Any = ctx.request_context.request
        _principal: Any = _request.scope.get("state", {}).get("principal") if _request is not None else None
        return _principal.name if _principal is not None else "local"

    def _run(
        self,
        ctx: Context,
        tool: str,
        arguments: dict[str, Any],
        call: Callable[[], Any],
    ) -> Any:
        _meta: dict[str, Any] = {
            "tool": tool,
            "caller": self._caller(ctx),
            "arguments": {_k: str(_v)[:500] for _k, _v in arguments.items() if _v is not None},
        }
        _started: float = time.monotonic()
        try:
            _result: Any = call()
        except (NodeError, DRAError) as e:
            _meta.update(error=type(e).__name__, message=str(e)[:1000])
            self._logger.info(f"tool failed: {tool}", extra={"metadata": _meta})
            raise ToolError(str(e)) from e
        except Exception as e:
            _meta.update(error=type(e).__name__, message=str(e)[:1000])
            self._logger.error(f"tool failed: {tool}", extra={"metadata": _meta}, exc_info=True)
            raise ToolError("internal error") from e
        _meta["elapsed_ms"] = round((time.monotonic() - _started) * 1000, 2)
        self._logger.info(f"tool ok: {tool}", extra={"metadata": _meta})
        return _result
