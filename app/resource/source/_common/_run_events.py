from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from types import TracebackType

from app.protocol.constant.constant import EventLevel
from app.protocol.metadata.partition_event import PartitionEvent


class RunEvents(logging.Handler):
    """
    Turns the warnings and errors one thread logs while a dataset runs into `PartitionEvent`.

    Use it as a context manager around the run, it only sees the records of the thread that created it,
    so datasets of one source that run in other threads do not leak into each other's events.
    The `code` and `partition` keys of the record metadata, when present, fill the event, otherwise
    the code is `log_warning` or `log_error` and the event is about the whole run.

    Args:
    ----------
        log_stream (logging.Logger):
            The stream the dataset logs to.
        level (int):
            Lowest level that becomes an event, default is logging.WARNING.

    Attributes:
    ----------
        events (list[PartitionEvent]):
            A copy of the events recorded so far, in the order they were logged.

    """

    def __init__(
        self,
        log_stream: logging.Logger,
        level: int = logging.WARNING,
    ) -> None:
        super().__init__(level=level)
        self._log_stream = log_stream
        self._thread: int = threading.get_ident()
        self._events: list[PartitionEvent] = []

    @property
    def events(self) -> list[PartitionEvent]:
        return list(self._events)

    def emit(
        self,
        record: logging.LogRecord,
    ) -> None:
        if record.thread != self._thread:
            return
        _metadata: dict = getattr(record, "metadata", None) or {}
        _is_error: bool = record.levelno >= logging.ERROR
        _default_code: str = "log_error" if _is_error else "log_warning"
        self._events.append(
            PartitionEvent(
                level=EventLevel.ERROR if _is_error else EventLevel.WARNING,
                code=str(_metadata.get("code") or _default_code),
                message=record.getMessage(),
                partition=str(_metadata.get("partition") or ""),
                ts=datetime.fromtimestamp(record.created, timezone.utc),
            )
        )

    def __enter__(self) -> RunEvents:
        self._log_stream.addHandler(self)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._log_stream.removeHandler(self)
