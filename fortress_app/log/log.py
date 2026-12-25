from __future__ import annotations

import json
import logging
import uuid
from collections import deque
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, ClassVar


class _JsonFormat(logging.Formatter):
    def format(
        self,
        record: logging.LogRecord,
    ) -> str:
        _row: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        _metadata: Any = getattr(record, "metadata", None)
        if _metadata:
            _row["metadata"] = _metadata
        if record.exc_info:
            _row["exception"] = self.formatException(record.exc_info)[-2000:]
        return json.dumps(
            _row,
            ensure_ascii=False,
            default=str,
        )


class NodeLog:
    """
    The log of the node: console and a rotating JSON lines file the node can read back.

    Args:
    ----------
        directory (Path):
            Folder of the log file.
        level (str):
            Lowest level written.

    Attributes:
    ----------
        logger (logging.Logger):
            Write through it, pass structured values as `extra={"metadata": {...}}`.

    Methods:
    ----------
        tail(limit: int = 200) -> list[dict]:
            Records of the current file, newest first.
        close() -> None:
            Release the file.

    """

    # ---------- Class variables ----------
    _file_name: ClassVar[str] = "node.log"
    _max_bytes: ClassVar[int] = 5 * 1024 * 1024
    _backups: ClassVar[int] = 3

    # ---------- Instance variables ----------
    logger: logging.Logger
    _path: Path

    def __init__(
        self,
        directory: Path,
        level: str = "INFO",
    ) -> None:
        _directory: Path = Path(directory)
        _directory.mkdir(
            parents=True,
            exist_ok=True,
        )
        self._path = _directory / self._file_name
        self.logger = logging.getLogger(f"fortress.node.{uuid.uuid4().hex}")
        self.logger.setLevel(level)
        self.logger.propagate = False

        _file: RotatingFileHandler = RotatingFileHandler(
            self._path,
            maxBytes=self._max_bytes,
            backupCount=self._backups,
            encoding="utf-8",
        )
        _file.setFormatter(_JsonFormat())
        _console: logging.StreamHandler = logging.StreamHandler()
        _console.setFormatter(_JsonFormat())
        self.logger.addHandler(_file)
        self.logger.addHandler(_console)

    # ---------- Public methods ----------
    def tail(
        self,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        with self._path.open(encoding="utf-8", errors="replace") as _handle:
            _lines: deque[str] = deque(_handle, maxlen=limit)
        _rows: list[dict[str, Any]] = []
        for _line in reversed(_lines):
            try:
                _rows.append(json.loads(_line))
            except ValueError:
                continue
        return _rows

    def close(self) -> None:
        for _handler in list(self.logger.handlers):
            self.logger.removeHandler(_handler)
            _handler.close()
