from __future__ import annotations

import hashlib
import os
import threading
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import ClassVar
from uuid import uuid4

import duckdb

from fortress_app.dra.errors import (
    DRAError,
    DRAQueryError,
    DRAQueryTimeoutError,
    DRARefreshError,
    DRARejectedError,
)
from fortress_app.dra.guard import DRAGuard
from fortress_app.dra.limits import DRALimits
from fortress_app.dra.result import DRADataResult
from fortress_app.mount._common import DRAMount, DRASecret


class DRASession:
    """
    Read-only query session, confined to the directories it was built with.

    A mount becomes the view `<vault>.<source>.<dataset>` over exactly its files, and is rebuilt when the files
    change. A vault is a catalog of its own.
    Only one SELECT is accepted and the engine configuration is locked at construction.

    Args:
    ----------
        directories (list[str]):
            Every folder the session may read, fixed for its life.
        secrets (Mapping[str, DRASecret]):
            Secret name to credentials, empty for local files.
        limits (DRALimits | None):
            Limits, defaults when omitted.

    Methods:
    ----------
        covers(directories) -> bool:
            Whether all of them are readable by the session.
        refresh(secrets) -> None:
            Replace the credentials that changed.
        query(sql, mounts=()) -> DRADataResult:
            Mount the datasets and run one SELECT under the limits.
        close() -> None:
            Release the engine.

    """

    # ---------- Class variables ----------
    _batch_rows: ClassVar[int] = 1024
    # The S3 client reads a CA bundle over TLS, which the locked engine refuses unless it is allowed
    _ca_bundles: ClassVar[tuple[str, ...]] = (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/ca-bundle.pem",
        "/etc/ssl/cert.pem",
    )
    # Arrow hands these back as Decimal(38, 0), a JSON string, but they are plain integers (SUM of integers)
    _huge_int_types: ClassVar[frozenset[str]] = frozenset({"HUGEINT", "UHUGEINT"})

    # ---------- Instance variables ----------
    session_id: str
    limits: DRALimits
    _directories: frozenset[str]
    _digests: dict[str, str]
    _mounted: dict[str, str]
    _refreshed_at: float
    _lock: threading.RLock
    _mount_lock: threading.Lock
    _closed: bool
    _con: duckdb.DuckDBPyConnection

    def __init__(
        self,
        directories: list[str],
        secrets: Mapping[str, DRASecret] | None = None,
        limits: DRALimits | None = None,
    ) -> None:
        _secrets: Mapping[str, DRASecret] = secrets or {}
        self.session_id = uuid4().hex
        self.limits = limits or DRALimits()
        self._directories = frozenset(DRAGuard.check_directory(_d) for _d in directories)
        self._digests = {_n: self._digest(_n, _s) for _n, _s in _secrets.items()}
        self._mounted = {}
        self._refreshed_at = time.monotonic()
        self._lock = threading.RLock()
        self._mount_lock = threading.Lock()
        self._closed = False
        self._con = self._connect(_secrets)

    # ---------- Properties ----------
    @property
    def refreshed_at(self) -> float:
        return self._refreshed_at

    # ---------- Public methods ----------
    def covers(
        self,
        directories: list[str],
    ) -> bool:
        return self._directories.issuperset(directories)

    def refresh(
        self,
        secrets: Mapping[str, DRASecret],
    ) -> None:
        with self._lock:
            self._ensure_open()
            for _name, _secret in secrets.items():
                _digest: str = self._digest(_name, _secret)
                if _digest == self._digests.get(_name):
                    continue
                try:
                    self._con.execute(self._secret_sql(_name, _secret))
                except duckdb.Error as e:
                    # The statement holds the secret, so neither it nor the engine message is passed on
                    raise DRARefreshError(f"cannot refresh credentials: {type(e).__name__}") from None
                self._digests[_name] = _digest
            self._refreshed_at = time.monotonic()

    def query(
        self,
        sql: str,
        mounts: list[DRAMount] | tuple[DRAMount, ...] = (),
    ) -> DRADataResult:
        with self._lock:
            self._ensure_open()
            DRAGuard.check_statement(self._con, sql)
            _cur: duckdb.DuckDBPyConnection = self._con.cursor()

        _limits: DRALimits = self.limits
        _started: float = time.perf_counter()
        try:
            # The timeout covers mounting as well
            with self._budget(_cur) as _timed_out:
                try:
                    for _mount in mounts:
                        self._mount(_cur, _mount)
                    _result: DRADataResult = self._fetch(_cur, sql)
                except duckdb.Error as e:
                    if _timed_out.is_set():
                        raise DRAQueryTimeoutError(f"query exceeded {_limits.timeout_seconds}s") from e
                    raise DRAQueryError(f"{type(e).__name__}: {e}") from e
        finally:
            _cur.close()

        return DRADataResult(
            columns=_result.columns,
            types=_result.types,
            rows=_result.rows,
            truncated_by=_result.truncated_by,
            elapsed_ms=round((time.perf_counter() - _started) * 1000, 3),
        )

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._con.close()

    # ---------- Private methods ----------
    def _ensure_open(self) -> None:
        if self._closed:
            raise DRAError("session is closed")

    def _connect(
        self,
        secrets: Mapping[str, DRASecret],
    ) -> duckdb.DuckDBPyConnection:
        _con: duckdb.DuckDBPyConnection = duckdb.connect(":memory:")
        if secrets:
            # The extension and the secrets must be in place before external access is turned off.
            # INSTALL is a no-op once the extension is on disk, autoinstall is off
            _con.execute("INSTALL httpfs")
            _con.execute("LOAD httpfs")
            _bundles: str = ", ".join(DRAGuard.stringify_sql(_p) for _p in self._ca_bundles if os.path.isfile(_p))
            if _bundles:
                _con.execute(f"SET allowed_paths=[{_bundles}]")
            for _name, _secret in secrets.items():
                try:
                    _con.execute(self._secret_sql(_name, _secret))
                except duckdb.Error as e:
                    # As in `refresh`, the engine message may quote the statement
                    raise DRARefreshError(f"cannot create credentials: {type(e).__name__}") from None
        # No spilling: with external access off the engine aborts the process when it cleans its temp dir
        _con.execute("SET temp_directory=''")
        _dirs: str = ", ".join(DRAGuard.stringify_sql(_d) for _d in sorted(self._directories))
        # Order matters: allowed_directories can not be set once external access is off
        _con.execute(f"SET allowed_directories=[{_dirs}]")
        _con.execute("SET enable_external_access=false")
        _con.execute("SET autoinstall_known_extensions=false")
        _con.execute("SET autoload_known_extensions=false")
        _con.execute(f"SET memory_limit='{self.limits.memory_limit_mb}MB'")
        _con.execute(f"SET threads={self.limits.threads}")
        _con.execute("SET lock_configuration=true")
        return _con

    @classmethod
    def _digest(
        cls,
        name: str,
        secret: DRASecret,
    ) -> str:
        # The statement is the single source of what the engine holds, only its hash is kept
        return hashlib.sha256(cls._secret_sql(name, secret).encode()).hexdigest()

    @staticmethod
    def _secret_sql(
        name: str,
        secret: DRASecret,
    ) -> str:
        _q = DRAGuard.stringify_sql
        _parts: list[str] = [
            "TYPE s3",
            f"ENDPOINT {_q(secret.endpoint)}",
            f"REGION {_q(secret.region)}",
            f"URL_STYLE {_q(secret.url_style)}",
            f"USE_SSL {'true' if secret.use_ssl else 'false'}",
            f"SCOPE {_q(secret.scope)}",
            f"KEY_ID {_q(secret.key_id)}",
            f"SECRET {_q(secret.secret)}",
        ]
        if secret.session_token:
            _parts.append(f"SESSION_TOKEN {_q(secret.session_token)}")
        return f"CREATE OR REPLACE SECRET {name} ({', '.join(_parts)})"

    @contextmanager
    def _budget(
        self,
        cur: duckdb.DuckDBPyConnection,
    ) -> Generator[threading.Event]:
        _timed_out: threading.Event = threading.Event()

        def _stop() -> None:
            _timed_out.set()
            cur.interrupt()

        # The interrupt must hit the cursor that runs the work, not the parent connection
        _timer: threading.Timer = threading.Timer(self.limits.timeout_seconds, _stop)
        _timer.daemon = True
        _timer.start()
        try:
            yield _timed_out
        finally:
            _timer.cancel()

    def _mount(
        self,
        cur: duckdb.DuckDBPyConnection,
        mount: DRAMount,
    ) -> None:
        _vault: str
        _source: str
        _dataset: str
        _vault, _source, _dataset = DRAGuard.check_mount(mount)
        if not self.covers([mount.directory]):
            raise DRARejectedError(f"{mount.name} is not readable by this session")
        if not mount.files:
            raise DRAQueryError(f"{mount.name} has no compact data, compact it first")

        _files: str = ", ".join(DRAGuard.stringify_sql(_f) for _f in mount.files)
        _digest: str = hashlib.sha256(_files.encode()).hexdigest()
        with self._mount_lock:
            if self._mounted.get(mount.name) == _digest:
                return
            cur.execute(f"ATTACH IF NOT EXISTS ':memory:' AS \"{_vault}\"")
            cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{_vault}"."{_source}"')
            # Compact files hold the partition columns, so no hive partitioning
            cur.execute(
                f'CREATE OR REPLACE VIEW "{_vault}"."{_source}"."{_dataset}" AS '
                f"SELECT * FROM read_parquet([{_files}], hive_partitioning=false, union_by_name=true)"
            )
            self._mounted[mount.name] = _digest

    def _fetch(
        self,
        cur: duckdb.DuckDBPyConnection,
        sql: str,
    ) -> DRADataResult:
        _limits: DRALimits = self.limits
        _max_bytes: int = int(_limits.max_result_mb * 1024 * 1024)
        _rel: duckdb.DuckDBPyRelation = cur.sql(sql)
        _columns: list[str] = list(_rel.columns)
        _types: list[str] = [str(_t) for _t in _rel.types]
        _huge: list[int] = [_i for _i, _t in enumerate(_types) if _t in self._huge_int_types]
        _rows: list[list] = []
        _size: int = 0
        _truncated_by: str | None = None
        for _batch in _rel.to_arrow_reader(self._batch_rows):
            _room: int = _limits.max_rows - len(_rows)
            if _batch.num_rows > _room:
                _batch = _batch.slice(0, _room)
                _truncated_by = "rows"
            if _size + _batch.nbytes > _max_bytes:
                # Keep the share of rows that fits, so a tiny cap still returns something
                _fit: int = int((_max_bytes - _size) * _batch.num_rows / _batch.nbytes)
                _batch = _batch.slice(0, _fit)
                _truncated_by = "size"
            _size += _batch.nbytes
            _values: list[list] = [_c.to_pylist() for _c in _batch.columns]
            for _i in _huge:
                _values[_i] = [None if _v is None else int(_v) for _v in _values[_i]]
            _rows.extend(list(_r) for _r in zip(*_values))
            if _truncated_by:
                break
        return DRADataResult(
            columns=_columns,
            types=_types,
            rows=_rows,
            truncated_by=_truncated_by,
        )
