from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from app.internal.constant.servicekind import ServiceKind
from app.service._common._service import BaseService
from app.service._common.auth import TokenAuth
from app.service._common.http import RESOURCE_METADATA_PATH, BearerAuthMiddleware, JsonResponse
from app.service._common.oidc import OidcAuth
from app.service.mcphost.service.tools import build_server
from app.service.node.client.fleet import NodeFleet
from app.service.node.client.node import NodeClient
from app.setting.service import McpHostServiceSetting, NodeEndpointSetting

_LOCAL_HOSTS: tuple[str, ...] = (
    "127.0.0.1:*",
    "localhost:*",
    "[::1]:*",
)
_LOCAL_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:*",
    "http://localhost:*",
    "http://[::1]:*",
)


def _metadata_url(resource: str) -> str:
    # RFC 9728: the well-known path goes between the host and the path of the resource
    _url = urlsplit(resource)
    return f"{_url.scheme}://{_url.netloc}{RESOURCE_METADATA_PATH}{_url.path.rstrip('/')}"


def _resource_metadata_routes(resource: str, issuer: str) -> list[Route]:
    _document: dict[str, Any] = {
        "resource": resource,
        "authorization_servers": [issuer],
        "bearer_methods_supported": ["header"],
    }

    async def _serve(request: Request) -> Response:
        return JsonResponse(_document)

    return [
        Route(RESOURCE_METADATA_PATH, _serve, methods=["GET"]),
        Route(f"{RESOURCE_METADATA_PATH}/{{rest:path}}", _serve, methods=["GET"]),
    ]


class McpHostService(BaseService[McpHostServiceSetting]):
    """
    MCP host, lets an AI client list, inspect and query the datasets of its nodes

    The host holds no data and no logic of its own: every tool is answered by a `NodeClient`.
    A host serves every node of `setting.nodes`, or only the one `node` names.
    Starting needs at least one node that answers, runs and accepts the token, so a wrong endpoint
    or token on every node fails the start. A node that is down at start or later is reported by
    `list_nodes` and does not stop the others.

    The MCP route needs a bearer token of `setting.auth` (one per device). The host names the user
    of each query to the node, which runs it in a session of its own and audits it by name.

    Args:
    ----------
        setting (McpHostServiceSetting):
            MCP host service setting
        node (str | None):
            Name of the only node in `setting.nodes` to serve, defaults to all of them
        clients (Mapping[str, NodeClient] | None):
            Ready-made clients by node name, a node without one gets an `HttpNodeClient` of its
            setting, a given client is not closed by the service
        auth (TokenAuth | None):
            Verifier of the user tokens, required by `asgi_app`
        access (OidcAuth | None):
            Verifier of the OIDC JWT (the Cloudflare Access assertion, or a JWT-shaped bearer token),
            defaults to one built from `setting.access` when that is set. A request carrying one is
            authenticated by it alone.

    Attributes:
    ----------
        nodes (list[NodeEndpointSetting]):
            The nodes this host serves

    Methods:
    ----------
        asgi_app(host=None) -> Starlette:
            The streamable HTTP application of the MCP server, the service must be running
        health() -> dict:
            Service state and whether each node answers

    """

    kind = ServiceKind.MCPHOST

    def __init__(
        self,
        setting: McpHostServiceSetting,
        node: str | None = None,
        clients: Mapping[str, NodeClient] | None = None,
        auth: TokenAuth | None = None,
        access: OidcAuth | None = None,
    ) -> None:
        super().__init__(setting)
        self._nodes: list[NodeEndpointSetting] = self._select_nodes(setting, node)
        self._fleet = NodeFleet(self._nodes, clients)
        self._auth: TokenAuth | None = auth
        if access is None and setting.access is not None:
            access = OidcAuth(setting.access)
        self._access: OidcAuth | None = access
        self._server: MCPServer | None = None

    @property
    def nodes(self) -> list[NodeEndpointSetting]:
        return list(self._nodes)

    @staticmethod
    def _select_nodes(
        setting: McpHostServiceSetting,
        name: str | None,
    ) -> list[NodeEndpointSetting]:
        if name is None:
            return list(setting.nodes)
        for _node in setting.nodes:
            if _node.name == name:
                return [_node]
        _names: list[str] = [n.name for n in setting.nodes]
        _msg: str = f"node '{name}' is not in the setting, known nodes: {_names}"
        raise ValueError(_msg)

    def _start(self) -> None:
        try:
            _clients: dict[str, NodeClient] = self._fleet.open()
            # Side by side, so a slow node does not delay the start by its own time for each of the others
            with ThreadPoolExecutor(max_workers=len(_clients)) as _pool:
                _failures: list[Exception | None] = list(_pool.map(self._probe, _clients.items()))
            _errors: list[Exception] = [e for e in _failures if e is not None]
            if len(_errors) == len(_clients):
                raise _errors[0]
            self._server = build_server(
                _clients,
                self.log,
                fanout_timeout_seconds=self.setting.fanout_timeout_seconds,
                descriptions={n.name: n.description for n in self._nodes},
            )
        except BaseException:
            self._fleet.close()
            raise

    def _probe(self, item: tuple[str, NodeClient]) -> Exception | None:
        _name, _client = item
        try:
            self._check(_name, _client)
        except Exception as e:
            # A node that is down now may be back later, only all of them down fails the start
            self.log.warning(
                f"node not available at start: {_name}",
                metadata={"node": _name, "error": type(e).__name__},
            )
            return e
        return None

    @staticmethod
    def _check(
        name: str,
        client: NodeClient,
    ) -> None:
        _health: dict[str, Any] = client.health()
        if not _health.get("is_running"):
            _msg: str = f"node '{name}' is not running, state is {_health.get('state')}"
            raise RuntimeError(_msg)
        # The health route needs no token
        # so this is what proves the token works
        client.list_sources()

    def _stop(self) -> None:
        self._server = None
        self._fleet.close()

    def asgi_app(
        self,
        host: str | None = None,
    ) -> Starlette:
        if self._server is None:
            _msg: str = f"{self.kind} is not running, state is {self.state}"
            raise RuntimeError(_msg)
        if self._auth is None:
            _msg: str = f"{self.kind} has no auth, it would serve the data to anyone"
            raise RuntimeError(_msg)
        # The transport rejects any Host or Origin that is neither loopback nor a public host
        _public: list[str] = list(self.setting.public_hosts)
        _allowed_hosts: list[str] = [
            *_LOCAL_HOSTS,  # Include local hosts for development and loopback access
            *_public,  # Include public hosts specified in the setting
        ]
        _allowed_origins: list[str] = [
            *_LOCAL_ORIGINS,  # Include local origins for development and loopback access
            *(f"https://{_h}" for _h in _public),  # Include public hosts specified in the setting
        ]
        _security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=_allowed_hosts,
            allowed_origins=_allowed_origins,
        )
        _app: Starlette = self._server.streamable_http_app(
            host=host or self.setting.host,
            streamable_http_path="/",
            transport_security=_security,
            stateless_http=True,  # enabled stateless_http to fix session loss in chatGPT
            json_response=True,  # enabled JSON response for API requests
        )
        _resource: str | None = self.setting.resource
        if _resource is not None:
            if self._access is None:
                _msg = f"{self.kind} has a resource but no access, there is no authorization server to name"
                raise RuntimeError(_msg)
            _app.router.routes[:0] = _resource_metadata_routes(_resource, self._access.issuer)
        _app.add_middleware(
            BearerAuthMiddleware,
            auth=self._auth,
            log=self.log,
            public_paths=frozenset(),
            access=self._access,
            resource_metadata_url=_metadata_url(_resource) if _resource is not None else None,
        )
        return _app

    def health(self) -> dict:
        _res: dict = super().health()
        _nodes: list[dict[str, Any]] = []
        for _node in self._nodes:
            _entry: dict[str, Any] = {"name": _node.name, "reachable": False}
            _client: NodeClient | None = self._fleet.clients.get(_node.name)
            if _client is not None:
                try:
                    _entry["state"] = _client.health().get("state")
                    _entry["reachable"] = True
                except Exception:
                    pass
            _nodes.append(_entry)
        _res["nodes"] = _nodes
        return _res
