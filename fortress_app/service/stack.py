from __future__ import annotations

import signal
import socket
import threading
from dataclasses import dataclass
from typing import Any

import uvicorn
from starlette.types import ASGIApp

from fortress_app.auth import AccessAuth, SigningKeys
from fortress_app.mcptool import McpToolbox
from fortress_app.peer import BasePeer, PeerFactory
from fortress_app.portal import Fleet, Portal
from fortress_app.service.http import NodeHttp
from fortress_app.service.service import NodeService
from fortress_app.setting import HubSetting, NodeSetting
from fortress_app.web import WebConsole


@dataclass(
    kw_only=True,
    frozen=True,
)
class Listener:
    """One application and where it listens."""

    name: str
    app: ASGIApp
    host: str
    port: int
    tls_certfile: str | None = None
    tls_keyfile: str | None = None


class NodeStack:
    """
    Everything one process serves: the node, and on the primary node also the web console and MCP.

    Args:
    ----------
        setting (NodeSetting):
            The node, `hub` makes it the primary one.
        keys (SigningKeys | None):
            Source of the Access signing keys, for tests.

    Attributes:
    ----------
        service (NodeService):
            The node.
        fleet (Fleet | None):
            Every node, on the primary one.

    Methods:
    ----------
        listeners() -> list[Listener]:
            The applications, the node first.
        serve() -> None:
            Start, serve until interrupted, stop.

    """

    # ---------- Instance variables ----------
    setting: NodeSetting
    service: NodeService
    fleet: Fleet | None
    _keys: SigningKeys | None

    def __init__(
        self,
        setting: NodeSetting,
        keys: SigningKeys | None = None,
    ) -> None:
        self.setting = setting
        self.service = NodeService(setting)
        self.fleet = None
        self._keys = keys
        _hub: HubSetting | None = setting.hub
        if _hub is not None:
            _peers: list[BasePeer] = [PeerFactory.load(self.service, _hub.description)]
            _peers += [PeerFactory.load(_p) for _p in _hub.peers]
            self.fleet = Fleet(
                _peers,
                setting.work_dir / "fleet",
                self.service.log.logger,
                refresh_seconds=_hub.refresh_seconds,
            )

    # ---------- Public methods ----------
    def listeners(self) -> list[Listener]:
        _listeners: list[Listener] = [
            Listener(
                name="node",
                app=NodeHttp(self.service).build(),
                host=self.setting.host,
                port=self.setting.port,
                tls_certfile=self.setting.tls_certfile,
                tls_keyfile=self.setting.tls_keyfile,
            )
        ]
        _hub: HubSetting | None = self.setting.hub
        if _hub is None:
            return _listeners

        _portal: Portal = Portal(self.fleet)
        _web: WebConsole = WebConsole(
            _portal,
            self.service.log.logger,
            _hub.display_timezone,
            mirrors=self.service.mirrors,
        )
        _listeners.append(
            Listener(
                name="web",
                app=_web.app(self._access(_hub.web.audience), _hub.web.public_hosts),
                host=_hub.web.host,
                port=_hub.web.port,
            )
        )
        if _hub.mcp is not None:
            _toolbox: McpToolbox = McpToolbox(_portal, self.service.log.logger)
            _listeners.append(
                Listener(
                    name="mcp",
                    app=_toolbox.app(self._access(_hub.mcp.audience), _hub.mcp.public_hosts, _hub.mcp.host),
                    host=_hub.mcp.host,
                    port=_hub.mcp.port,
                )
            )
        return _listeners

    def serve(self) -> None:
        _listeners: list[Listener] = self.listeners()
        # Bound before anything starts, so a taken port fails the start
        _sockets: list[socket.socket] = []
        try:
            for _listener in _listeners:
                _sockets.append(self._bind(_listener))
        except OSError:
            for _socket in _sockets:
                _socket.close()
            raise
        _servers: list[uvicorn.Server] = [
            uvicorn.Server(
                uvicorn.Config(
                    _l.app,
                    ssl_certfile=_l.tls_certfile,
                    ssl_keyfile=_l.tls_keyfile,
                    log_level="info",
                )
            )
            for _l in _listeners
        ]
        # uvicorn re-raises the signal once stopped, ignore it so what follows still runs
        signal.signal(signal.SIGTERM, self._ignore)
        self.service.start()
        if self.fleet is not None:
            self.fleet.start()
        # Only the server on the main thread takes signals, it stops the others
        _threads: list[threading.Thread] = [
            threading.Thread(
                target=_server.run,
                kwargs={"sockets": [_socket]},
                name=f"serve-{_listener.name}",
                daemon=True,
            )
            for _listener, _server, _socket in zip(_listeners[1:], _servers[1:], _sockets[1:])
        ]
        for _thread in _threads:
            _thread.start()
        try:
            _servers[0].run(sockets=[_sockets[0]])
        except KeyboardInterrupt:
            pass
        finally:
            for _server in _servers[1:]:
                _server.should_exit = True
            for _thread in _threads:
                _thread.join(timeout=10)
            if self.fleet is not None:
                self.fleet.stop()
            self.service.stop()

    # ---------- Private methods ----------
    def _access(
        self,
        audience: str | None,
    ) -> AccessAuth | None:
        _hub: HubSetting = self.setting.hub
        if _hub.access is None or audience is None:
            return None
        return AccessAuth(
            _hub.access,
            audience,
            self._keys,
        )

    @staticmethod
    def _bind(
        listener: Listener,
    ) -> socket.socket:
        _family: int = socket.AF_INET6 if ":" in listener.host else socket.AF_INET
        _socket: socket.socket = socket.socket(_family, socket.SOCK_STREAM)
        _socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            _socket.bind((listener.host, listener.port))
        except OSError as e:
            _socket.close()
            raise OSError(f"{listener.name}: cannot listen on {listener.host}:{listener.port}: {e.strerror}") from None
        return _socket

    @staticmethod
    def _ignore(
        signum: int,
        frame: Any,
    ) -> None:
        return None
