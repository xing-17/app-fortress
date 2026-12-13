from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.service.node.client.fleet import NodeFleet
from app.service.node.client.httpnode import HttpNodeClient
from app.service.node.client.node import NodeClient
from app.setting.service import NodeEndpointSetting


def _node(name: str, token: str | None = "t" * 8) -> NodeEndpointSetting:
    return NodeEndpointSetting(name=name, endpoint="http://127.0.0.1:1", token=token)


class TestNodeFleet:
    def test_node_without_client_gets_http_client(self):
        _fleet = NodeFleet([_node("a")])
        try:
            assert isinstance(_fleet.open()["a"], HttpNodeClient)
        finally:
            _fleet.close()

    def test_injected_client_is_used_and_not_closed(self):
        _fake = MagicMock(spec=NodeClient)
        _fleet = NodeFleet([_node("a")], {"a": _fake})
        assert _fleet.open() == {"a": _fake}
        _fleet.close()
        _fake.close.assert_not_called()
        assert _fleet.clients == {}

    def test_injected_client_of_unknown_node_raises(self):
        with pytest.raises(ValueError, match=r"\['nope'\]"):
            NodeFleet([_node("a")], {"nope": MagicMock(spec=NodeClient)})

    def test_failed_open_closes_what_it_built(self):
        _fleet = NodeFleet([_node("a"), _node("b", token=None)])
        with pytest.raises(ValueError, match="no token"):
            _fleet.open()
        assert _fleet.clients == {}
