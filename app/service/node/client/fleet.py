from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.service.node.client.httpnode import HttpNodeClient
from app.service.node.client.node import NodeClient
from app.setting.service import NodeEndpointSetting


class NodeFleet:
    """
    The clients of the nodes a host serves, by node name

    A node without a ready-made client gets an `HttpNodeClient` of its setting. `close` closes only
    the clients it built, an injected client belongs to the caller.

    Args:
    ----------
        nodes (Sequence[NodeEndpointSetting]):
            The nodes to serve, in the order shown
        injected (Mapping[str, NodeClient] | None):
            Ready-made clients by node name, every name must be in `nodes`

    Methods:
    ----------
        open() -> dict[str, NodeClient]:
            Build the clients, closes what it built when one fails
        close() -> None:
            Close the clients it built and forget all of them

    """

    def __init__(
        self,
        nodes: Sequence[NodeEndpointSetting],
        injected: Mapping[str, NodeClient] | None = None,
    ) -> None:
        self._nodes: list[NodeEndpointSetting] = list(nodes)
        self._injected: dict[str, NodeClient] = dict(injected or {})
        _known: set[str] = {n.name for n in self._nodes}
        _unknown: list[str] = [n for n in self._injected if n not in _known]
        if _unknown:
            raise ValueError(f"clients for nodes {_unknown} that are not in the setting")

        self.clients: dict[str, NodeClient] = {}
        self._owned: list[NodeClient] = []

    def open(self) -> dict[str, NodeClient]:
        try:
            for _node in self._nodes:
                _client: NodeClient | None = self._injected.get(_node.name)
                if _client is None:
                    _client = HttpNodeClient.from_setting(_node)
                    self._owned.append(_client)
                self.clients[_node.name] = _client
        except BaseException:
            self.close()
            raise
        return self.clients

    def close(self) -> None:
        for _client in self._owned:
            _client.close()
        self._owned = []
        self.clients = {}
