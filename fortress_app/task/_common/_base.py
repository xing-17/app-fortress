from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from fortress_app.task._common._model import TaskInvocation


class BaseTaskProbe(ABC):
    """
    Reads what a compute platform did with the scheduled tasks, one subclass per platform.

    Methods:
    ----------
        invocations(function, since) -> list[TaskInvocation]:
            Invocations started since, newest first.
        logs(function, since, until, limit) -> list[dict]:
            Log lines of a function, newest first.

    """

    # ---------- Public methods ----------
    @abstractmethod
    def invocations(
        self,
        function: str,
        since: datetime,
    ) -> list[TaskInvocation]:
        """Invocations started since, newest first."""

    @abstractmethod
    def logs(
        self,
        function: str,
        since: datetime,
        until: datetime,
        limit: int,
    ) -> list[dict[str, Any]]:
        """Log lines of a function, newest first."""
