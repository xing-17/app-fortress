from __future__ import annotations

import os
import re
from functools import cache
from itertools import combinations
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import duckdb
import yaml
from dotenv import load_dotenv
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

_NAME_PATTERN: str = r"^[A-Za-z0-9_-]{1,32}$"
# A vault name is written unquoted in SQL
_VAULT_PATTERN: str = r"^[a-z_][a-z0-9_]{0,31}$"
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


@cache
def _reserved_names() -> frozenset[str]:
    with duckdb.connect() as _con:
        _rows = _con.execute("select keyword_name from duckdb_keywords() where keyword_category = 'reserved'")
        _keywords: set[str] = {_r[0] for _r in _rows.fetchall()}
    return frozenset(_keywords | {"main", "memory", "temp", "system", "information_schema", "pg_catalog"})


class _Setting(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )


class IdentitySetting(_Setting):
    """
    Who reads a vault, on the cloud of its filesystem.

    Attributes:
    ----------
        access_key_id (SecretStr | None):
            Static key, default is the credential chain of the platform (the ECS or instance role).
        access_key_secret (SecretStr | None):
            Set together with `access_key_id`.
        role_arn (str | None):
            Role assumed on top of the key or the chain.
        external_id (str | None):
            External id of the role.

    """

    access_key_id: SecretStr | None = None
    access_key_secret: SecretStr | None = None
    role_arn: str | None = Field(None, min_length=1)
    external_id: str | None = Field(None, min_length=1)

    @model_validator(mode="after")
    def _check(self) -> IdentitySetting:
        if (self.access_key_id is None) != (self.access_key_secret is None):
            raise ValueError("identity: access_key_id and access_key_secret go together")
        if self.external_id is not None and self.role_arn is None:
            raise ValueError("identity: external_id needs role_arn")
        return self


class LocationSetting(_Setting):
    """
    Where a vault is and who reads it.

    Attributes:
    ----------
        filesystem (Literal["local", "oss", "s3"]):
            Storage of the vault.
        bucket (str):
            Bucket name, the root directory for `local`.
        prefix (str):
            Folder of the vault in the bucket, default is the root.
        region (str | None):
            Required for `oss` and `s3`.
        endpoint (str | None):
            URL of an S3 compatible service, `s3` only, default AWS.
        in_vpc (bool):
            Use the OSS VPC endpoint, default is False.
        identity (IdentitySetting | None):
            Default is the credential chain of the platform, not for `local`.

    """

    filesystem: Literal["local", "oss", "s3"]
    bucket: str = Field(..., min_length=1)
    prefix: str = ""
    region: str | None = None
    endpoint: str | None = None
    in_vpc: bool = False
    identity: IdentitySetting | None = None

    @model_validator(mode="after")
    def _check_location(self) -> LocationSetting:
        if self.filesystem != "local" and not self.region:
            raise ValueError(f"{self.bucket}: region is required for {self.filesystem}")
        if self.filesystem == "local" and self.identity is not None:
            raise ValueError(f"{self.bucket}: identity is not for local")
        if self.endpoint is not None and self.filesystem != "s3":
            raise ValueError(f"{self.bucket}: endpoint is only for s3")
        return self

    @property
    def folder(self) -> tuple[str, ...]:
        """The vault root as path segments, to tell whether two vaults overlap."""
        if self.filesystem == "local":
            return ("local", *(Path(self.bucket).expanduser().resolve() / self.prefix.strip("/")).parts)
        return (self.filesystem, self.endpoint or "", self.bucket, *filter(None, self.prefix.split("/")))


class VaultSetting(LocationSetting):
    """
    What every vault of a node has, a node holds `FortressSetting` and `MirrorSetting` vaults.

    Attributes:
    ----------
        name (str):
            Vault name, unique on the node, the first part of `<vault>.<source>.<dataset>`.
        sources (list[str] | None):
            Only serve these sources, default is every folder under `sources/`.

    """

    name: str = Field(..., pattern=_VAULT_PATTERN)
    sources: list[str] | None = None

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if value in _reserved_names():
            raise ValueError(f"vault name {value!r} is reserved in SQL")
        return value


class FortressSetting(VaultSetting):
    """A vault the engine writes and the node only reads, `kind: fortress`."""

    kind: Literal["fortress"]


class MirrorSetting(VaultSetting):
    """
    A copy of an upstream vault that the node syncs, `kind: mirror`. `sources` also limits what is copied.

    Attributes:
    ----------
        upstream (LocationSetting):
            The vault it is copied from.
        tier (Literal["compact", "all"]):
            `compact` copies what queries read, `all` adds the origin files and the runs. Fixed by the first sync.
        every_hours (float | None):
            Sync on this interval, the first one included. Default is by hand only.

    """

    kind: Literal["mirror"]
    upstream: LocationSetting
    tier: Literal["compact", "all"] = "compact"
    every_hours: float | None = Field(None, gt=0)


_AnyVault = Annotated[FortressSetting | MirrorSetting, Field(discriminator="kind")]


class QuerySetting(_Setting):
    """
    Limits of the query engine and of the paged results.

    Attributes:
    ----------
        max_sessions (int):
            Query sessions held at once, one per caller.
        session_idle_seconds (float):
            Idle time before a session is closed, 0 keeps it.
        memory_limit_mb (int):
            Memory of one session, nothing spills to disk.
        timeout_seconds (float):
            Wall-clock limit of one query.
        max_rows (int):
            Row cap of a result.
        max_result_mb (float):
            Size cap of a result.
        threads (int):
            Engine threads per session.
        wait_seconds (float):
            A query still running after this returns its id to fetch later.
        result_ttl_seconds (float):
            How long a finished result can be paged.
        spool_max_mb (float):
            Total size of the results kept on disk, the oldest go first.
        max_inflight (int):
            Queries running at once, more are refused.

    """

    max_sessions: int = Field(2, ge=1)
    session_idle_seconds: float = Field(3600, ge=0)
    memory_limit_mb: int = Field(1024, ge=16)
    timeout_seconds: float = Field(180, gt=0)
    max_rows: int = Field(50_000, ge=1)
    max_result_mb: float = Field(128, gt=0)
    threads: int = Field(2, ge=1)
    wait_seconds: float = Field(40, ge=0)
    result_ttl_seconds: float = Field(600, gt=0)
    spool_max_mb: float = Field(512, gt=0)
    max_inflight: int = Field(4, ge=1)


class MachineSetting(_Setting):
    """
    Host machine snapshots.

    Attributes:
    ----------
        interval_seconds (float):
            Seconds between two snapshots.
        retention_hours (float):
            How far back snapshots are kept, also across restarts.

    """

    interval_seconds: float = Field(60, gt=0)
    retention_hours: float = Field(12, gt=0)

    @property
    def max_snapshots(self) -> int:
        return max(1, int(self.retention_hours * 3600 // self.interval_seconds))


class ScheduleSetting(_Setting):
    """
    One schedule, as the deployment made it on the compute platform.

    Attributes:
    ----------
        name (str):
            Aliyun timer trigger or AWS EventBridge Scheduler schedule.
        function (str):
            Function or Glue job it starts, the engine records it as the owner of the runs.
        cron (str):
            `cron(...)` of EventBridge Scheduler, or the 6 fields or `@every <n><unit>` of Function Compute.
        timezone (str):
            IANA zone the expression is read in.
        enabled (bool):
            Whether it fires.
        source (str):
            Source it runs.
        vault (str | None):
            The fortress vault it writes, only needed when the node has several.
        action (Literal["run", "compact", "manifest"]):
            Action of the engine.
        datasets (list[str] | None):
            Dataset patterns, a `!` in front takes the matches out; None is every dataset.

    """

    name: str = Field(..., min_length=1)
    function: str = Field(..., min_length=1)
    cron: str = Field(..., min_length=1)
    timezone: str = "UTC"
    enabled: bool = True
    source: str = Field(..., min_length=1)
    vault: str | None = None
    action: Literal["run", "compact", "manifest"] = "run"
    datasets: list[str] | None = None

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"unknown time zone {value!r}") from e
        return value


class TaskSetting(_Setting):
    """
    The schedules of this node, the deployment writes them.

    Attributes:
    ----------
        provider (Literal["aliyun", "aws"]):
            Compute platform: Function Compute, or Glue jobs.
        region (str):
            Region of the compute.
        schedules (list[ScheduleSetting]):
            The tasks. The node never asks the platform what is scheduled.
        account_id (str | None):
            Aliyun account, part of the FC endpoint; required on aliyun.
        in_vpc (bool):
            Use the internal endpoints of Aliyun.
        sls_project (str | None):
            Aliyun log project of the functions, task logs are off without it.
        sls_logstore (str | None):
            Set together with `sls_project`.
        grace_minutes (float):
            A task not invoked this long after its time is missed.
        failure_streak (int):
            This many failed invocations in a row need a person.
        cache_seconds (float):
            How long the answers of the platform are reused.

    """

    provider: Literal["aliyun", "aws"] = "aliyun"
    region: str
    schedules: list[ScheduleSetting] = Field(..., min_length=1)
    account_id: str | None = Field(None, min_length=1)
    in_vpc: bool = True
    sls_project: str | None = None
    sls_logstore: str | None = None
    grace_minutes: float = Field(30, ge=0)
    failure_streak: int = Field(3, ge=2)
    cache_seconds: float = Field(60, ge=0)

    @model_validator(mode="after")
    def _check(self) -> TaskSetting:
        if (self.sls_project is None) != (self.sls_logstore is None):
            raise ValueError("tasks: sls_project and sls_logstore go together")
        if self.provider == "aliyun" and self.account_id is None:
            raise ValueError("tasks: account_id is required on aliyun")
        _names: list[str] = [_s.name for _s in self.schedules]
        if len(set(_names)) != len(_names):
            raise ValueError("tasks: schedule names must be unique")
        # A Glue job run does not say which schedule started it
        _functions: set[str] = {_s.function for _s in self.schedules}
        if self.provider == "aws" and len(_functions) != len(self.schedules):
            raise ValueError("tasks: one schedule for each Glue job")
        return self


class AccessSetting(_Setting):
    """
    Cloudflare Access in front of the web console and MCP, the only way in from outside.

    Attributes:
    ----------
        team_domain (str):
            `<team>.cloudflareaccess.com`.
        users (dict[str, str]):
            User name to the email Access verified, nobody else is let in.

    """

    team_domain: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]*\.cloudflareaccess\.com$")
    users: dict[str, str] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check(self) -> AccessSetting:
        for _name, _email in self.users.items():
            if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$", _name):
                raise ValueError(f"access: {_name!r} is not a user name")
            if "@" not in _email:
                raise ValueError(f"access: {_name} has no email")
        _emails: list[str] = [_e.lower() for _e in self.users.values()]
        if len(set(_emails)) != len(_emails):
            raise ValueError("access: two users share an email")
        return self


class FaceSetting(_Setting):
    """
    Where the web console or MCP listens, behind a tunnel on loopback.

    Attributes:
    ----------
        host (str):
            Address to listen on.
        port (int):
            Port to listen on.
        public_hosts (list[str]):
            Host names it is reached by besides loopback.
        audience (str | None):
            AUD tag of its Cloudflare Access application.

    """

    host: str = "127.0.0.1"
    port: int = Field(..., ge=1, le=65535)
    public_hosts: list[str] = Field(default_factory=list)
    audience: str | None = Field(None, min_length=16)

    @field_validator("public_hosts")
    @classmethod
    def _lowercase(
        cls,
        value: list[str],
    ) -> list[str]:
        for _host in value:
            if "/" in _host or "*" in _host:
                raise ValueError(f"public_hosts: {_host!r} is not a host name")
        return [_h.strip().lower() for _h in value]


class PeerSetting(_Setting):
    """
    Another node this one reaches, the description is what the AI and the web are told about it.

    Attributes:
    ----------
        name (str):
            Node name.
        endpoint (str):
            Base URL of its node service, https unless loopback.
        secret (SecretStr):
            Its node secret.
        description (str):
            Where it runs and what it holds.
        headers (dict[str, SecretStr]):
            Extra headers, e.g. a Cloudflare Access service token.
        ca_file (str | None):
            The only certificate trusted for it, for a self-signed one.
        ca_pem (str | None):
            Same, the PEM text itself.

    """

    name: str = Field(..., pattern=_NAME_PATTERN)
    endpoint: str
    secret: SecretStr
    description: str = ""
    headers: dict[str, SecretStr] = Field(default_factory=dict)
    ca_file: str | None = None
    ca_pem: str | None = None

    @model_validator(mode="after")
    def _check(self) -> PeerSetting:
        _url = urlsplit(self.endpoint)
        if _url.scheme != "https" and not (_url.scheme == "http" and _url.hostname in _LOOPBACK_HOSTS):
            raise ValueError(f"peer {self.name}: endpoint must be https, http only for loopback")
        if len(self.secret.get_secret_value()) < 32:
            raise ValueError(f"peer {self.name}: secret must be at least 32 characters")
        if self.ca_file and self.ca_pem:
            raise ValueError(f"peer {self.name}: set either ca_file or ca_pem")
        return self


class HubSetting(_Setting):
    """
    What makes a node the primary one: web console, MCP and the other nodes it speaks for.

    Attributes:
    ----------
        description (str):
            What the AI and the web are told about this node.
        display_timezone (str):
            IANA timezone of the times on the web pages.
        access (AccessSetting | None):
            Cloudflare Access, without it the web answers loopback only and there is no MCP.
        web (FaceSetting):
            Web console.
        mcp (FaceSetting | None):
            MCP, needs `access` and an audience.
        peers (list[PeerSetting]):
            The other nodes.
        refresh_seconds (float):
            How often every node is asked for its status, also how an outage is noticed.

    """

    description: str = ""
    display_timezone: str = "UTC"
    access: AccessSetting | None = None
    web: FaceSetting = FaceSetting(port=8802)
    mcp: FaceSetting | None = None
    peers: list[PeerSetting] = Field(default_factory=list)
    refresh_seconds: float = Field(60, gt=0)

    @field_validator("display_timezone")
    @classmethod
    def _zone(
        cls,
        value: str,
    ) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"display_timezone: {value!r} is not an IANA timezone") from None
        return value

    @model_validator(mode="after")
    def _check(self) -> HubSetting:
        if self.mcp is not None and (self.access is None or self.mcp.audience is None):
            raise ValueError("hub: mcp needs access and mcp.audience, it has no other way in")
        if self.web.audience is not None and self.access is None:
            raise ValueError("hub: web.audience needs access")
        return self


class NodeSetting(_Setting):
    """
    Everything one node needs, read from one YAML file.

    `${NAME}` in a string is filled from the environment, a `.env` next to the file is loaded first and never
    overrides what is already set.

    Attributes:
    ----------
        name (str):
            Node name.
        host (str):
            Address to listen on, anything but loopback needs TLS.
        port (int):
            Port to listen on.
        secret (SecretStr):
            Bearer secret a host sends, at least 32 characters.
        tls_certfile (str | None):
            Certificate, set together with `tls_keyfile`.
        tls_keyfile (str | None):
            Private key of the certificate.
        work_dir (Path):
            Writable folder of the node: logs, result pages, machine snapshots.
        log_level (str):
            Level of the node log.
        catalog_cache_seconds (float):
            How long the catalog of a source is reused.
        vaults (list[FortressSetting | MirrorSetting]):
            Vaults of the node, each states its `kind` and has a folder of its own.
        query (QuerySetting):
            Query limits.
        machine (MachineSetting):
            Machine snapshots.
        tasks (TaskSetting | None):
            Scheduled tasks, none on a node without scheduled compute.
        hub (HubSetting | None):
            Web console, MCP and peers, only on the primary node.

    Methods:
    ----------
        load(path: str | Path) -> NodeSetting:
            Read a setting file.

    """

    # ---------- Class variables ----------
    _variable: ClassVar[re.Pattern[str]] = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

    name: str = Field(..., pattern=_NAME_PATTERN)
    host: str = "127.0.0.1"
    port: int = Field(8800, ge=1, le=65535)
    secret: SecretStr
    tls_certfile: str | None = None
    tls_keyfile: str | None = None
    work_dir: Path = Path("./local/node")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    catalog_cache_seconds: float = Field(60, ge=0)
    vaults: list[_AnyVault] = Field(..., min_length=1)
    query: QuerySetting = QuerySetting()
    machine: MachineSetting = MachineSetting()
    tasks: TaskSetting | None = None
    hub: HubSetting | None = None

    @model_validator(mode="after")
    def _check(self) -> NodeSetting:
        if self.hub is not None:
            _peers: list[str] = [self.name, *(_p.name for _p in self.hub.peers)]
            if len(set(_peers)) != len(_peers):
                raise ValueError(f"duplicate node names: {_peers}")
            _ports: list[int] = [self.port, self.hub.web.port]
            _ports += [self.hub.mcp.port] if self.hub.mcp else []
            if len(set(_ports)) != len(_ports):
                raise ValueError(f"node, web and mcp need their own ports: {_ports}")
        if len(self.secret.get_secret_value()) < 32:
            raise ValueError("secret must be at least 32 characters")
        if (self.tls_certfile is None) != (self.tls_keyfile is None):
            raise ValueError("tls_certfile and tls_keyfile go together")
        if self.host not in _LOOPBACK_HOSTS and self.tls_certfile is None:
            raise ValueError(f"listening on {self.host} needs tls_certfile and tls_keyfile")
        _names: list[str] = [_v.name for _v in self.vaults]
        if len(set(_names)) != len(_names):
            raise ValueError(f"duplicate vault names: {_names}")
        for _a, _b in combinations(self.vaults, 2):
            _short, _long = sorted((_a.folder, _b.folder), key=len)
            if _long[: len(_short)] == _short:
                raise ValueError(f"vaults {_a.name!r} and {_b.name!r} share a folder, each needs its own")
        if self.tasks is not None:
            _fortresses: list[str] = [_v.name for _v in self.vaults if isinstance(_v, FortressSetting)]
            for _s in self.tasks.schedules:
                if _s.vault is None and len(_fortresses) != 1:
                    raise ValueError(f"tasks: {_s.name} needs `vault`, one of the fortress vaults {_fortresses}")
                if _s.vault is not None and _s.vault not in _fortresses:
                    raise ValueError(f"tasks: {_s.name} writes {_s.vault!r}, not one of {_fortresses}")
        return self

    # ---------- Class methods ----------
    @classmethod
    def load(
        cls,
        path: str | Path,
    ) -> NodeSetting:
        _path: Path = Path(path).expanduser()
        if not _path.is_file():
            raise ValueError(f"setting file not found: {_path}")
        load_dotenv(
            _path.parent / ".env",
            override=False,
        )
        _raw: Any = yaml.safe_load(_path.read_text(encoding="utf-8"))
        if not isinstance(_raw, dict):
            raise ValueError(f"setting file must hold a mapping: {_path}")
        return cls.model_validate(cls._expand(_raw))

    # ---------- Private methods ----------
    @classmethod
    def _expand(
        cls,
        value: Any,
    ) -> Any:
        if isinstance(value, dict):
            return {_k: cls._expand(_v) for _k, _v in value.items()}
        if isinstance(value, list):
            return [cls._expand(_v) for _v in value]
        if not isinstance(value, str):
            return value

        def _fill(
            _match: re.Match[str],
        ) -> str:
            _found: str | None = os.environ.get(_match.group(1))
            if _found is None:
                raise ValueError(f"environment variable {_match.group(1)} is not set")
            return _found

        return cls._variable.sub(
            _fill,
            value,
        )
