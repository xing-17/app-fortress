from __future__ import annotations

import re
from typing import ClassVar

import duckdb

from fortress_app.dra.errors import DRARejectedError
from fortress_app.mount._common import DRAMount


class DRAGuard:
    """
    What the engine is allowed to see, checked again on the DRA side.

    Methods:
    ----------
        check_statement(conn, sql) -> None:
            Exactly one SELECT, else DRARejectedError.
        check_mount(mount) -> tuple[str, str]:
            (vault, source, dataset) of a mount whose names and paths are safe.
        check_directory(directory) -> str:
            The directory when it is safe to allow.
        stringify_sql(value) -> str:
            A quoted SQL string literal.

    """

    # ---------- Class variables ----------
    _identifier: ClassVar[re.Pattern[str]] = re.compile(r"^[a-z_][a-z0-9_]{0,62}\Z")
    _bad_path: ClassVar[re.Pattern[str]] = re.compile(r"[\x00-\x1f'\"\\*?\[]")

    # Schemas and catalogs the engine owns, a vault or source of one of these names would collide with them
    _reserved: ClassVar[frozenset[str]] = frozenset(
        {
            "main",
            "memory",
            "temp",
            "system",
            "information_schema",
            "pg_catalog",
        }
    )

    # ---------- Class methods ----------
    @classmethod
    def check_statement(
        cls,
        conn: duckdb.DuckDBPyConnection,
        sql: str,
    ) -> None:
        if not isinstance(sql, str) or not sql.strip():
            raise DRARejectedError("empty statement")
        try:
            _statements: list = conn.extract_statements(sql)
        except duckdb.Error as e:
            raise DRARejectedError(f"cannot parse statement: {e}") from e
        if len(_statements) != 1:
            raise DRARejectedError(f"exactly one statement is allowed, got {len(_statements)}")
        if _statements[0].type != duckdb.StatementType.SELECT:
            raise DRARejectedError(f"{_statements[0].type.name} statement is not supported, use SELECT")

    @classmethod
    def check_mount(
        cls,
        mount: DRAMount,
    ) -> tuple[str, str, str]:
        _parts: list[str] = mount.name.split(".")
        if len(_parts) != 3 or not all(cls._identifier.match(_p) for _p in _parts):
            raise DRARejectedError(f"dataset name must be '<vault>.<source>.<dataset>', got {mount.name!r}")
        if _parts[0] in cls._reserved:
            raise DRARejectedError(f"vault name {_parts[0]!r} is reserved")
        if _parts[1] in cls._reserved:
            raise DRARejectedError(f"source name {_parts[1]!r} is reserved")
        cls.check_directory(mount.directory)
        for _file in mount.files:
            cls._check_path(_file)
            if not _file.startswith(mount.directory):
                raise DRARejectedError("file is outside the directory of the dataset")
        return _parts[0], _parts[1], _parts[2]

    @classmethod
    def check_directory(
        cls,
        directory: str,
    ) -> str:
        cls._check_path(directory)
        if not (directory.startswith("/") or directory.startswith("s3://")):
            raise DRARejectedError("mount paths must be absolute or s3://")
        return directory

    @staticmethod
    def stringify_sql(
        value: str,
    ) -> str:
        _escaped: str = value.replace("'", "''")
        return f"'{_escaped}'"

    # ---------- Private methods ----------
    @classmethod
    def _check_path(
        cls,
        path: str,
    ) -> None:
        if cls._bad_path.search(path):
            raise DRARejectedError("invalid characters in mount")
        if ".." in path.split("/"):
            raise DRARejectedError("'..' is not allowed in mount paths")
