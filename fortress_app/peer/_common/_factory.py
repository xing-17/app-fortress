from __future__ import annotations

from fortress_app.peer._common._base import BasePeer
from fortress_app.service.service import NodeService
from fortress_app.setting import PeerSetting


class PeerFactory:
    """
    Build the peer of a node: the running service itself, or another node over HTTP.

    Methods:
    ----------
        load(target: NodeService | PeerSetting, description: str = "") -> BasePeer:
            `description` is only for this node, a remote one carries its own.

    """

    # ---------- Class methods ----------
    @classmethod
    def load(
        cls,
        target: NodeService | PeerSetting,
        description: str = "",
    ) -> BasePeer:
        if isinstance(target, PeerSetting):
            from fortress_app.peer.http.peer import HttpPeer

            return HttpPeer(target)

        from fortress_app.peer.local.peer import LocalPeer

        return LocalPeer(
            target,
            description,
        )
