from __future__ import annotations

from app.service.node.dra.errors import (
    DRABusyError,
    DRAQueryError,
    DRAQueryTimeoutError,
    DRARejectedError,
)


class NodeSourceNotFoundError(LookupError):
    """Source does not exist on this node"""


class NodeDatasetNotFoundError(LookupError):
    """Dataset does not exist on this node"""


class NodeRunNotFoundError(LookupError):
    """Dataset run does not exist on this node"""


class NodeBusyError(RuntimeError):
    """Node cannot take the dataset run now, the caller may retry later"""


class NodeBadRequestError(ValueError):
    """Bad request made to this node"""


class NodeUnauthorizedError(PermissionError):
    """Unauthorized request made to this node"""


class NodeUnknownError(RuntimeError):
    """Unknown error occurred on this node"""


class NodeUnavailableError(ConnectionError):
    """Node cannot be reached or did not answer in time"""


# Errors a node words for its caller, with the HTTP status it answers
# the client rebuilds them by name, a host passes their message on as it is
CALLER_ERRORS: dict[type[Exception], int] = {
    NodeSourceNotFoundError: 404,
    NodeDatasetNotFoundError: 404,
    NodeRunNotFoundError: 404,
    NodeBadRequestError: 400,
    DRARejectedError: 400,
    DRAQueryError: 400,
    DRAQueryTimeoutError: 408,
    NodeBusyError: 503,
    DRABusyError: 503,
}
