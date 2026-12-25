from __future__ import annotations

import json
import logging
import re
import uuid
from collections import deque
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, ClassVar


class _JsonFormat(logging.Formatter):
    # Credentials an error may quote, the log is shown on the web
    _credentials: ClassVar[tuple[tuple[re.Pattern[str], str], ...]] = (
        # Secret statement of the engine, the closing quote may be cut off
        (re.compile(r"(?i)\b(SECRET|KEY_ID|SESSION_TOKEN)(\s+)'(?:[^']|'')*'?"), r"\1\2'***'"),
        # `name=value` and `name: value` of URLs, headers and JSON
        (
            re.compile(
                r"(?i)((?:secret|token|password|signature|credential|access_?key(?:_?id)?)(?![\w-])"
                r"[\"']?\s*[=:]\s*[\"']?)[^\s\"'&,;<>)}\]]+"
            ),
            r"\1***",
        ),
        (re.compile(r"(?i)(<\w*(?:AccessKeyId|Secret|Token|Signature)\w*>)[^<]+"), r"\1***"),
        (re.compile(r"(?i)\b(Bearer\s+)[\w.~+/=-]{16,}"), r"\1***"),
        (re.compile(r"\b(?:AKIA|ASIA|LTAI|STS\.)[A-Za-z0-9]{12,}"), "***"),
    )

    def format(
        self,
        record: logging.LogRecord,
    ) -> str:
        _row: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "message": self._scrub(record.getMessage()),
        }
        _metadata: Any = getattr(record, "metadata", None)
        if _metadata:
            _row["metadata"] = self._scrub(_metadata)
        if record.exc_info:
            # Scrubbed before it is cut, a cut may separate a value from its name
            _row["exception"] = self._scrub(self.formatException(record.exc_info))[-4000:]
        return json.dumps(
            _row,
            ensure_ascii=False,
            default=str,
        )

    @classmethod
    def _scrub(
        cls,
        value: Any,
    ) -> Any:
        if isinstance(value, dict):
            return {_k: cls._scrub(_v) for _k, _v in value.items()}
        if isinstance(value, (list, tuple)):
            return [cls._scrub(_v) for _v in value]
        if isinstance(value, str):
            for _pattern, _replacement in cls._credentials:
                value = _pattern.sub(_replacement, value)
        return value


class NodeLog:
    """
    The log of the node: console and a rotating JSON lines file the node can read back.

    Credentials quoted in a message, metadata or traceback are masked, by their usual forms only.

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
