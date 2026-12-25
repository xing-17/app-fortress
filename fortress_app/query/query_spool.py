from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from pydantic_core import to_json


class QuerySpool:
    """
    Query results on disk, one JSON line per row, so a page is read without holding the result in memory.

    Args:
    ----------
        directory (Path):
            Folder of the results, emptied on start, a result does not outlive the process.

    Methods:
    ----------
        write(query_id, rows) -> list[int]:
            Store the rows, returns the byte offset of every row and the end.
        read(query_id, offsets, start, count) -> list[list]:
            Rows `start` to `start + count`.
        remove(query_id) -> None:
            Delete a result.

    """

    # ---------- Instance variables ----------
    directory: Path

    def __init__(
        self,
        directory: Path,
    ) -> None:
        self.directory = Path(directory)
        shutil.rmtree(
            self.directory,
            ignore_errors=True,
        )
        self.directory.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )

    # ---------- Public methods ----------
    def write(
        self,
        query_id: str,
        rows: list[list[Any]],
    ) -> list[int]:
        _offsets: list[int] = [0]
        with self._path(query_id).open("wb") as _handle:
            for _row in rows:
                _line: bytes = to_json(
                    _row,
                    inf_nan_mode="null",
                    bytes_mode="base64",
                )
                _handle.write(_line + b"\n")
                _offsets.append(_offsets[-1] + len(_line) + 1)
        return _offsets

    def read(
        self,
        query_id: str,
        offsets: list[int],
        start: int,
        count: int,
    ) -> list[list[Any]]:
        _end: int = min(start + count, len(offsets) - 1)
        if start >= _end:
            return []
        with self._path(query_id).open("rb") as _handle:
            _handle.seek(offsets[start])
            _chunk: bytes = _handle.read(offsets[_end] - offsets[start])
        return [json.loads(_l) for _l in _chunk.splitlines()]

    def remove(
        self,
        query_id: str,
    ) -> None:
        self._path(query_id).unlink(missing_ok=True)

    # ---------- Private methods ----------
    def _path(
        self,
        query_id: str,
    ) -> Path:
        return self.directory / f"{query_id}.jsonl"
