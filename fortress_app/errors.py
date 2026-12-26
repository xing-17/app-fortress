from __future__ import annotations


class NodeError(Exception):
    """Base of the errors a caller of the node can cause, the message is safe to return."""


class NodeBadRequestError(NodeError):
    """The request is malformed."""


class NodeNotFoundError(NodeError):
    """No such source, dataset, run, query or task."""


class PeerUnavailableError(NodeError):
    """Another node did not answer."""


class PeerUnauthorizedError(NodeError):
    """Another node, or the gateway in front of it, refused the credentials of this one."""


class PeerOutdatedError(PeerUnavailableError):
    """Another node answers in the format of an older version."""
