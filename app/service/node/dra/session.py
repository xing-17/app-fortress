from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from uuid import uuid4

import duckdb

from app.service.node.dra.mount import DRAMount

from .errors import (
    DRAError,
    DRAQueryError,
    DRAQueryTimeoutError,
    DRARefreshError,
    DRARejectedError,
)
from .guard import DRAGuard
from .limits import DRALimits
from .result import (
    DRAColumnDefinition,
    DRADataResult,
    DRADefinitionResult,
)

_BATCH_ROWS = 1024

# Every identifier a statement could name, a dataset is referenced only when its source and its name both appear
_WORD = re.compile(r"[a-z_][a-z0-9_]*")

# The CA bundles of the common Linux distributions, the ones DuckDB itself names in its error.
# The S3 client reads one over TLS, which the locked engine refuses unless it is allowed.
_CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
    "/etc/ssl/cert.pem",
)

# Arrow hands these back as Decimal(38, 0), a JSON string
# but they are plain integers (SUM of integers)
_HUGE_INT_TYPES = frozenset({"HUGEINT", "UHUGEINT"})


class DRASession:
    """
    Read-only query session over mounted datasets

    Each mount becomes a view `<source>.<dataset>`, created the first time a statement names it: binding
    a view reads every file of the dataset, so doing it for all mounts at once is what a large node cannot
    afford. Only a single SELECT is accepted, reads are confined to the mount scopes, and the engine
    configuration is locked at construction, so all mounts must be given up front.

    Args:
    ----------
        mounts (Mapping[str, DRAMount]):
            Dataset name "<source>.<dataset>" -> mount
        limits (DRALimits | None):
            Limits, defaults when omitted

    Methods:
    ----------
        refresh(mounts):
            Replace the secrets of s3 mounts whose credentials changed, nothing to do for file mounts
        definition(name):
            Live schema of a mounted dataset
        query(sql):
            Run one SELECT under the limits
        close():
            Release the engine

    """

    def __init__(
        self,
        mounts: Mapping[str, DRAMount],
        limits: DRALimits | None = None,
    ) -> None:
        if not mounts:
            raise DRARejectedError("at least one mount is required")

        self.session_id = uuid4().hex
        self.created_at_monotonic = time.monotonic()
        self._limits = limits or DRALimits()
        self._lock = threading.RLock()
        self._closed = False

        # Validate everything before the engine exists
        # a rejected mount leaves nothing behind.
        _checked: dict[str, tuple[str, str, str, str, DRAMount]] = {}
        for _name, _mount in mounts.items():
            _source, _dataset = DRAGuard.split_dataset_name(_name)
            _scope, _glob = DRAGuard.check_mount(_mount)
            _checked[_name] = (_source, _dataset, _scope, _glob, _mount)
        self._scopes = {name: c[2] for name, c in _checked.items()}
        self._views = {name: (c[0], c[1], c[3], c[4]) for name, c in _checked.items()}
        self._partitions = {name: list(c[4].partitions) for name, c in _checked.items()}
        self._mounted: set[str] = set()
        self._mount_locks = {name: threading.Lock() for name in _checked}

        # Dataset name -> engine secret of each s3 mount, and the digest of what the secret holds
        _remote: dict[str, DRAMount] = {n: c[4] for n, c in _checked.items() if c[4].scheme == "s3"}
        self._secrets: dict[str, str] = {n: f"dra_s3_{i}" for i, n in enumerate(_remote)}
        self._digests: dict[str, str] = {n: self._digest(self._secrets[n], m) for n, m in _remote.items()}
        self._refreshed_at: float = time.monotonic()

        _sorted_scopes = sorted(set(self._scopes.values()))
        _secret_mounts = {self._secrets[n]: m for n, m in _remote.items()}
        self._con = self._connect(_sorted_scopes, _secret_mounts)
        try:
            for _source in sorted({c[0] for c in _checked.values()}):
                self._con.execute(f'CREATE SCHEMA IF NOT EXISTS "{_source}"')
        except BaseException:
            self._con.close()
            raise

    @property
    def names(self) -> list[str]:
        """Every dataset of the session, mounted or not."""
        return list(self._scopes)

    @property
    def has_secrets(self) -> bool:
        return bool(self._secrets)

    @property
    def refreshed_at(self) -> float:
        """Monotonic time of the build or the last successful refresh."""
        return self._refreshed_at

    def refresh(
        self,
        mounts: Mapping[str, DRAMount],
    ) -> None:
        """
        The mounted set must be unchanged. Secrets of s3 mounts whose credentials differ from the
        ones in the engine are replaced, the old secret stays when a replacement fails.

        """
        _scopes = {}
        for name, m in mounts.items():
            _scopes[name] = DRAGuard.check_mount(m)[0]

        if _scopes != self._scopes:
            raise DRARejectedError("mounts changed, open a new session")

        with self._lock:
            self._ensure_open()
            for _name, _secret in self._secrets.items():
                _mount = mounts[_name]
                if _mount.scheme != "s3":
                    raise DRARejectedError("mounts changed, open a new session")
                _digest = self._digest(_secret, _mount)
                if _digest == self._digests[_name]:
                    continue
                try:
                    self._con.execute(self._secret_sql(_secret, _mount, replace=True))
                except duckdb.Error as e:
                    # The statement holds the secret, so neither it nor the engine message is passed on
                    raise DRARefreshError(f"cannot refresh credentials of {_name}: {type(e).__name__}") from None
                self._digests[_name] = _digest
            self._refreshed_at = time.monotonic()

    def definition(
        self,
        name: str,
    ) -> DRADefinitionResult:
        _source, _dataset = DRAGuard.split_dataset_name(name)
        if name not in self._scopes:
            raise DRAError(f"unknown dataset {name!r}")

        with self._lock:
            self._ensure_open()
            _cur = self._con.cursor()

        try:
            with self._budget(_cur) as (_timed_out, _deadline):
                self._mount(_cur, name, _deadline, _timed_out)
                try:
                    _rows = _cur.execute(f'DESCRIBE "{_source}"."{_dataset}"').fetchall()
                except duckdb.Error as e:
                    if _timed_out.is_set():
                        raise self._timeout_error() from e
                    raise DRAQueryError(f"cannot describe {name}: {e}") from e
        finally:
            _cur.close()

        _cols: list[DRAColumnDefinition] = []
        for row in _rows:
            _col_name: str = row[0]
            _col_type: str = row[1]
            _col_nullable: bool = row[2] == "YES"
            _col_def: DRAColumnDefinition = DRAColumnDefinition(
                name=_col_name,
                type=_col_type,
                nullable=_col_nullable,
            )
            _cols.append(_col_def)

        return DRADefinitionResult(
            dataset=name,
            columns=_cols,
            partitions=list(self._partitions[name]),
        )

    def query(
        self,
        sql: str,
    ) -> DRADataResult:
        with self._lock:
            self._ensure_open()
            DRAGuard.check_statement(self._con, sql)
            _cur = self._con.cursor()
        return self._fetch(_cur, sql)

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._con.close()

    def __enter__(self) -> DRASession:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _ensure_open(self) -> None:
        if self._closed:
            raise DRAError("session is closed")

    def _connect(
        self,
        scopes: list[str],
        secrets: Mapping[str, DRAMount] | None = None,
    ) -> duckdb.DuckDBPyConnection:
        """In-memory engine confined to `scopes`, configuration locked, `secrets` is secret name -> s3 mount."""
        _con = duckdb.connect(":memory:")
        if secrets:
            # The extension and the secrets must be in place before external access is turned off.
            # INSTALL is a no-op once the extension is on disk; a fresh node has none and autoinstall is off
            _con.execute("INSTALL httpfs")
            _con.execute("LOAD httpfs")

            # Add bundle paths to allowed_paths
            _bundle_paths: list[str] = []
            for _path in _CA_BUNDLES:
                if os.path.isfile(_path):
                    _bundle_paths.append(DRAGuard.stringify_sql(_path))
            _bundles = ", ".join(_bundle_paths)
            if _bundles:
                _con.execute(f"SET allowed_paths=[{_bundles}]")
            for _secret, _m in secrets.items():
                _con.execute(self._secret_sql(_secret, _m))
        # No spilling: with external access off the engine
        # aborts the process when it cleans up its temp dir.
        _con.execute("SET temp_directory=''")
        _dirs = ", ".join(DRAGuard.stringify_sql(s) for s in scopes)
        # Order matters: allowed_directories can not be set
        # once external access is off or the config is locked.
        _con.execute(f"SET allowed_directories=[{_dirs}]")
        _con.execute("SET enable_external_access=false")
        _con.execute("SET autoinstall_known_extensions=false")
        _con.execute("SET autoload_known_extensions=false")
        _con.execute(f"SET memory_limit='{self._limits.memory_limit_mb}MB'")
        _con.execute(f"SET threads={self._limits.threads}")
        _con.execute("SET lock_configuration=true")
        return _con

    @classmethod
    def _digest(
        cls,
        name: str,
        m: DRAMount,
    ) -> str:
        # The statement is the single source of what the engine holds, only its hash is kept
        return hashlib.sha256(cls._secret_sql(name, m, replace=True).encode()).hexdigest()

    @staticmethod
    def _secret_sql(
        name: str,
        m: DRAMount,
        replace: bool = False,
    ) -> str:
        _q = DRAGuard.stringify_sql
        _parts = [
            "TYPE s3",
            f"ENDPOINT {_q(m.endpoint)}",
            f"REGION {_q(m.region)}",
            f"URL_STYLE {_q(m.url_style)}",
            f"USE_SSL {'true' if m.use_ssl else 'false'}",
            f"SCOPE {_q(m.scope)}",
        ]
        if m.key_id is not None:
            _key_id: str = m.key_id
            _secret: str = m.secret
            _parts += [
                f"KEY_ID {_q(_key_id)}",
                f"SECRET {_q(_secret)}",
            ]
        else:
            _parts += ["KEY_ID ''", "SECRET ''"]
        if m.session_token is not None:
            _session_token: str = m.session_token
            _parts.append(f"SESSION_TOKEN {_q(_session_token)}")
        _create = "CREATE OR REPLACE SECRET" if replace else "CREATE SECRET"
        return f"{_create} {name} ({', '.join(_parts)})"

    @contextmanager
    def _budget(
        self,
        cur: duckdb.DuckDBPyConnection,
    ) -> Generator[tuple[threading.Event, float]]:
        """Arm the timeout on `cur`, yields the event the timeout sets and the deadline in monotonic seconds."""
        _timed_out = threading.Event()

        def _stop() -> None:
            _timed_out.set()
            cur.interrupt()

        # Interrupt must hit the cursor that runs the work, not the parent connection.
        _timer = threading.Timer(self._limits.timeout_seconds, _stop)
        _timer.daemon = True
        _deadline = time.monotonic() + self._limits.timeout_seconds
        _timer.start()
        try:
            yield _timed_out, _deadline
        finally:
            _timer.cancel()

    def _timeout_error(self) -> DRAQueryTimeoutError:
        return DRAQueryTimeoutError(f"query exceeded {self._limits.timeout_seconds}s")

    def _referenced(
        self,
        sql: str,
    ) -> list[str]:
        """Datasets not mounted yet whose source and name both appear in `sql`, a name in a string only costs a mount."""
        _words = set(_WORD.findall(sql.lower()))
        return [
            name
            for name, (source, dataset, _, _) in self._views.items()
            if name not in self._mounted and source in _words and dataset in _words
        ]

    def _mount(
        self,
        cur: duckdb.DuckDBPyConnection,
        name: str,
        deadline: float,
        timed_out: threading.Event,
    ) -> None:
        """Create the view of `name` on `cur` unless it exists, one caller per dataset binds it, the others wait."""
        if name in self._mounted:
            return

        _lock = self._mount_locks[name]
        if not _lock.acquire(timeout=max(deadline - time.monotonic(), 0)):
            raise self._timeout_error()
        try:
            if name in self._mounted:
                return
            _source, _dataset, _glob, _mount = self._views[name]
            # Declared partitions come from the directory names,
            # as VARCHAR, the SQL casts what it needs.
            if _mount.partitions:
                _options = "hive_partitioning=true, hive_types_autocast=false"
            else:
                _options = "hive_partitioning=false"
            try:
                cur.execute(
                    f'CREATE OR REPLACE VIEW "{_source}"."{_dataset}" AS '
                    f"SELECT * FROM read_parquet({DRAGuard.stringify_sql(_glob)}, {_options}, union_by_name=true)"
                )
            except duckdb.Error as e:
                if timed_out.is_set():
                    raise self._timeout_error() from e
                raise DRAQueryError(f"cannot mount {name}: {e}") from e
            self._mounted.add(name)
        finally:
            _lock.release()

    def _fetch(
        self,
        cur: duckdb.DuckDBPyConnection,
        sql: str,
    ) -> DRADataResult:
        """Run one validated statement on `cur` with the timeout and the row/size caps applied."""
        _limits = self._limits
        _max_bytes = int(_limits.max_result_mb * 1024 * 1024)
        _start = time.perf_counter()
        try:
            # The timeout covers mounting the datasets the statement names as well
            with self._budget(cur) as (_timed_out, _deadline):
                try:
                    for _name in self._referenced(sql):
                        self._mount(cur, _name, _deadline, _timed_out)
                    _rel = cur.sql(sql)
                    _columns = list(_rel.columns)
                    _types = [str(t) for t in _rel.types]
                    _huge_columns = [i for i, t in enumerate(_types) if t in _HUGE_INT_TYPES]
                    _rows: list[list] = []
                    _size = 0
                    _truncated_by = None
                    for _batch in _rel.to_arrow_reader(_BATCH_ROWS):
                        _room = _limits.max_rows - len(_rows)
                        if _batch.num_rows > _room:
                            _batch = _batch.slice(0, _room)
                            _truncated_by = "rows"
                        if _size + _batch.nbytes > _max_bytes:
                            # Keep the share of rows that fits
                            # so a tiny cap still returns something.
                            _fit = int((_max_bytes - _size) * _batch.num_rows / _batch.nbytes)
                            _batch = _batch.slice(0, _fit)
                            _truncated_by = "size"
                        _size += _batch.nbytes
                        _values = [c.to_pylist() for c in _batch.columns]
                        for _i in _huge_columns:
                            _values[_i] = [None if v is None else int(v) for v in _values[_i]]
                        _rows.extend(list(r) for r in zip(*_values))
                        if _truncated_by:
                            break
                except duckdb.Error as e:
                    if _timed_out.is_set():
                        raise self._timeout_error() from e
                    if isinstance(e, duckdb.InterruptException):
                        raise DRAQueryError(str(e)) from e
                    raise DRAQueryError(f"{type(e).__name__}: {e}") from e
        finally:
            cur.close()

        return DRADataResult(
            columns=_columns,
            types=_types,
            rows=_rows,
            truncated=_truncated_by is not None,
            truncated_by=_truncated_by,
            elapsed_ms=round((time.perf_counter() - _start) * 1000, 3),
        )
