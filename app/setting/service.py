from __future__ import annotations

import hashlib
import hmac
import math
import re
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator

from app.internal.abstract.setting import IAbstractSetting
from app.internal.constant.servicekind import ServiceKind
from app.setting._log import LogSetting

# No wildcard, scheme or path: a Host header is a name with an optional port
_HOST_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*(:[0-9]{1,5})?\Z")

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# A bearer token is compared as is, so it has to be too long to guess
_MIN_TOKEN_LENGTH = 32

# Snapshots live in memory, this keeps a mistyped interval from eating it
_MAX_SNAPSHOTS = 10_000


class AbstractServiceSetting(IAbstractSetting):
    """
    Abstract service setting

    Attributes:
    ----------
        kind (ServiceKind): Service kind, fixed by each concrete setting
        enabled (bool): Whether the service is enabled
        log (LogSetting | None): Log configuration, defaults to
            console plus ./local/.logs/service/<kind>.log

    """

    kind: ServiceKind = Field(
        ...,
        description="[discriminator] Service kind",
    )
    enabled: bool = Field(
        default=True,
        description="[Optional] Whether the service is enabled",
    )
    log: LogSetting | None = Field(
        default=None,
        description="[Optional] Log configuration of the service",
    )

    @model_validator(mode="after")
    def _derive_log(self):
        if self.log is None:
            _log = LogSetting(
                name=str(self.kind),
                metadata={"service": str(self.kind)},
                file_path="./local/.logs/service",
            )
            object.__setattr__(self, "log", _log)
        return self


class MachineServiceSetting(AbstractServiceSetting):
    """
    Machine service setting, host machine status (disk, memory, cpu)

    Attributes:
    ----------
        kind (Literal[ServiceKind.MACHINE]): Service kind, fixed as MACHINE
        interval_seconds (int): Seconds between two snapshots
        retention_hours (float): How far back snapshots are kept, older ones are dropped
        max_snapshots (int): Snapshots kept at most, derived from the two above

    """

    kind: Literal[ServiceKind.MACHINE] = ServiceKind.MACHINE
    interval_seconds: int = Field(
        default=60,
        description="[Optional] Seconds between two snapshots",
        ge=1,
    )
    retention_hours: float = Field(
        default=12.0,
        description="[Optional] How far back snapshots are kept in hours",
        gt=0,
    )

    @property
    def max_snapshots(self) -> int:
        _retention: float = self.retention_hours * 3600
        return math.ceil(_retention / self.interval_seconds)

    @model_validator(mode="after")
    def _validate_max_snapshots(self):
        if self.max_snapshots > _MAX_SNAPSHOTS:
            _msg = (
                f"machine: {self.max_snapshots} snapshots exceed {_MAX_SNAPSHOTS}, "
                "raise interval_seconds or lower retention_hours"
            )
            raise ValueError(_msg)
        return self


class DRASetting(IAbstractSetting):
    """
    Query sandbox limits of the node

    Attributes:
    ----------
        timeout_seconds (float):
            Wall-clock limit of one query, the query is interrupted when exceeded
        max_rows (int):
            Row cap of one result, extra rows are dropped and the result is marked truncated
        max_result_mb (float):
            Size cap of one result in MB, extra rows are dropped and the result is marked truncated
        memory_limit_mb (int):
            Memory limit of the query engine, queries exceeding it fail
        threads (int):
            Worker threads of the query engine
        max_sessions (int):
            Max concurrent sessions, one per caller, the least recently used idle one is evicted
        max_session_idle_seconds (float):
            Max idle time before a session is closed, 0 disables
        refresh_interval_seconds (float):
            Min time between two credential refreshes of a session, 0 refreshes before every query

    """

    # Single query settings
    timeout_seconds: float = Field(
        default=120.0,
        description="[Optional] Wall-clock limit of one query in seconds",
        gt=0,
    )
    max_rows: int = Field(
        default=10_000,
        description="[Optional] Row cap of one result",
        ge=1,
    )
    max_result_mb: float = Field(
        default=64.0,
        description="[Optional] Size cap of one result in MB",
        gt=0,
    )
    memory_limit_mb: int = Field(
        default=1024,
        description="[Optional] Memory limit of the query engine in MB",
        ge=16,
    )
    threads: int = Field(
        default=4,
        description="[Optional] Worker threads of the query engine",
        ge=1,
    )

    # Group session settings
    max_sessions: int = Field(
        default=2,
        ge=1,
        description="[Optional] Max concurrent sessions",
    )
    max_session_idle_seconds: float = Field(
        default=3600.0,
        ge=0,
        description="[Optional] Max idle time before a session is closed, 0 disables",
    )
    refresh_interval_seconds: float = Field(
        default=120.0,
        ge=0,
        description="[Optional] Min time between two credential refreshes of a session, 0 refreshes before every query",
    )


class TokenSetting(IAbstractSetting):
    """
    One access token entry, a random secret the caller sends as a bearer token

    Attributes:
    ----------
        name (str):
            Token name, lowercase letters, digits and '-', the caller name in the logs
        token (SecretStr):
            The secret, at least 32 characters (`fortress auth new`),
            held as SecretStr so repr and export never show it
        description (str):
            What the token is for
        delegate (bool):
            May act for another caller named in the `X-Fortress-Caller` header,
            only for a host service that has already authenticated that caller

    """

    name: str = Field(
        ...,
        description="Token name",
        pattern=r"^[a-z0-9][a-z0-9-]{0,31}$",
    )
    token: SecretStr = Field(
        ...,
        description="The secret",
    )
    description: str = Field(
        default="",
        description="[Optional] What the token is for",
    )
    delegate: bool = Field(
        default=False,
        description="[Optional] Whether the token may act for a caller named in X-Fortress-Caller",
    )

    @field_validator("token")
    @classmethod
    def _validate_token(
        cls,
        value: SecretStr,
    ) -> SecretStr:
        if len(value.get_secret_value()) < _MIN_TOKEN_LENGTH:
            _msg: str = f"token must be at least {_MIN_TOKEN_LENGTH} characters, create one with `fortress auth new`"
            raise ValueError(_msg)
        return value


def derive_host_token(
    secret: SecretStr,
    host: ServiceKind,
) -> SecretStr:
    """
    The bearer token a host service uses on a node, derived from the node's secret

    HMAC-SHA256 of the host kind keyed with the secret, so every host gets its own token and the
    node and the host compute the same one from the same secret.
    """
    _mac = hmac.new(
        key=secret.get_secret_value().encode(),
        msg=f"fortress:v1:host:{host.value}".encode(),
        digestmod=hashlib.sha256,
    )
    return SecretStr(_mac.hexdigest())


def _check_secret(
    value: SecretStr | None,
) -> SecretStr | None:
    if value is not None and len(value.get_secret_value()) < _MIN_TOKEN_LENGTH:
        _msg: str = f"secret must be at least {_MIN_TOKEN_LENGTH} characters, create one with `fortress auth new`"
        raise ValueError(_msg)
    return value


class AuthSetting(IAbstractSetting):
    """
    Bearer token auth

    `tokens` is a list of entries, or a mapping where a name is followed by its secret or by
    `{token, description, delegate}`.

    Attributes:
    ----------
        tokens (list[TokenSetting]): Token entries, names must be unique

    """

    tokens: list[TokenSetting] = Field(
        default_factory=list,
        description="[Optional] Token entries",
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_masterfile(cls, data):
        if isinstance(data, dict) and "masterfile" in data:
            _msg: str = "auth: masterfile is gone, give each token its own secret (`fortress auth new`)"
            raise ValueError(_msg)
        return data

    @field_validator("tokens", mode="before")
    @classmethod
    def _expand_tokens(cls, value):
        if not isinstance(value, dict):
            return value
        _entries: list[dict] = []
        for _name, _item in value.items():
            _body: dict = _item if isinstance(_item, dict) else {"token": _item}
            _entries.append({"name": _name, **_body})
        return _entries

    @model_validator(mode="after")
    def _validate_tokens(self):
        _names = [t.name for t in self.tokens]
        if len(_names) != len(set(_names)):
            raise ValueError(f"auth: duplicate token names: {_names}")
        return self


class NodeServiceSetting(AbstractServiceSetting):
    """
    Node service setting, the data node (catalog, schema, quality, query)

    Attributes:
    ----------
        kind (Literal[ServiceKind.NODE]):
            Service kind, fixed as NODE
        host (str):
            Listen host, loopback by default
        port (int):
            Listen port
        tls_certfile (str | None):
            PEM certificate (chain) the node serves HTTPS with, set together with `tls_keyfile`
        tls_keyfile (str | None):
            PEM private key of the certificate
        max_threads (int):
            Sources that run at the same time
        manifest_interval_seconds (float):
            Seconds between two refreshes of the manifest of every vault, the
            manifest is also written when the node starts, 0 refreshes only then
        dra (DRASetting):
            Query sandbox limits
        auth (AuthSetting):
            Bearer token auth
        secret (SecretStr | None):
            Secret of this node, at least 32 characters (`fortress auth new`). The tokens of
            `mcphost` (may delegate) and `webhost` are derived from it, so no entry is needed in `auth`;
            a host gives the same secret in its `nodes[].secret`. An entry of the same name in `auth`
            wins. Use a different secret for every node.

    """

    kind: Literal[ServiceKind.NODE] = ServiceKind.NODE
    host: str = Field(
        default="127.0.0.1",
        description="[Optional] Listen host",
    )
    port: int = Field(
        default=8800,
        description="[Optional] Listen port",
        ge=1,
        le=65535,
    )
    tls_certfile: str | None = Field(
        default=None,
        description="[Optional] PEM certificate the node serves HTTPS with",
        min_length=1,
    )
    tls_keyfile: str | None = Field(
        default=None,
        description="[Optional] PEM private key of the certificate",
        min_length=1,
    )
    max_threads: int = Field(
        default=2,
        description="[Optional] The maximum number of threads to run source in parallel",
        ge=1,
    )
    manifest_interval_seconds: float = Field(
        default=300.0,
        description="[Optional] Seconds between two refreshes of the manifest of every vault, 0 refreshes only at start",
        ge=0,
    )
    dra: DRASetting = Field(
        default_factory=DRASetting,
        description="[Optional] Query sandbox limits",
    )
    auth: AuthSetting = Field(
        default_factory=AuthSetting,
        description="[Optional] Bearer token auth",
    )
    secret: SecretStr | None = Field(
        default=None,
        description="[Optional] Secret the host tokens of this node are derived from",
    )

    @field_validator("secret")
    @classmethod
    def _validate_secret(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        return _check_secret(value)

    @model_validator(mode="after")
    def _validate_tls(self):
        if (self.tls_certfile is None) != (self.tls_keyfile is None):
            _msg: str = "node: tls_certfile and tls_keyfile go together"
            raise ValueError(_msg)
        return self

    @model_validator(mode="after")
    def _derive_host_tokens(self):
        if self.secret is None:
            return self
        _known: set[str] = {t.name for t in self.auth.tokens}
        for _host, _delegate in (
            (ServiceKind.MCPHOST, True),
            (ServiceKind.WEBHOST, False),
        ):
            if _host.value in _known:
                continue
            self.auth.tokens.append(
                TokenSetting(
                    name=_host.value,
                    token=derive_host_token(self.secret, _host),
                    description="derived from the node secret",
                    delegate=_delegate,
                )
            )
        return self


class NodeEndpointSetting(IAbstractSetting):
    """
    Endpoint of a node, as seen from a host service

    Attributes:
    ----------
        name (str):
            Node name, matches SystemSetting.node of that node
        endpoint (str):
            Base URL of the node service
        description (str):
            What the AI should know about the node: where it runs, which storage it reads,
            how reliable its connection is. Shown by the MCP host in `list_nodes`
        token (SecretStr | None):
            Bearer token of this host on the node (the secret of its entry in the node's `auth`),
            held as SecretStr so repr and export never show it
        secret (SecretStr | None):
            The `secret` of the node, the host derives its token from it when `token` is not set
        headers (dict[str, SecretStr]):
            Extra request headers, for a node behind Cloudflare Access
            (`CF-Access-Client-Id`, `CF-Access-Client-Secret`), held as SecretStr like the token
        ca_file (str | None):
            PEM file of the only certificate (or CA) trusted for an `https` node, for a self-signed one
        ca_pem (str | None):
            Same as `ca_file`, the PEM text itself (a certificate is public, so it may live in the setting)

    """

    name: str = Field(
        ...,
        description="Node name",
        min_length=1,
    )
    endpoint: str = Field(
        ...,
        description="Base URL of the node service",
        min_length=1,
    )
    description: str = Field(
        default="",
        description="[Optional] Where the node runs, its storage and connection quality, shown to the AI by `list_nodes`",
    )
    token: SecretStr | None = Field(
        default=None,
        description="[Optional] Bearer token of this host on the node",
    )
    secret: SecretStr | None = Field(
        default=None,
        description="[Optional] Secret of the node, the host token is derived from it when `token` is not set",
    )
    headers: dict[str, SecretStr] = Field(
        default_factory=dict,
        description="[Optional] Extra request headers sent to the node, e.g. Cloudflare Access service token",
    )
    ca_file: str | None = Field(
        default=None,
        description="[Optional] PEM file of the certificate trusted for this node (self-signed)",
        min_length=1,
    )
    ca_pem: str | None = Field(
        default=None,
        description="[Optional] PEM text of the certificate trusted for this node (self-signed)",
        min_length=1,
    )

    @field_validator("secret")
    @classmethod
    def _validate_secret(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        return _check_secret(value)

    @model_validator(mode="after")
    def _validate_ca(self):
        if self.ca_file is not None and self.ca_pem is not None:
            _msg: str = f"node '{self.name}': set either ca_file or ca_pem, not both"
            raise ValueError(_msg)
        if (self.ca_file or self.ca_pem) and not self.endpoint.startswith("https://"):
            _msg = f"node '{self.name}': ca_file/ca_pem need an https endpoint"
            raise ValueError(_msg)
        return self


def _default_nodes() -> list[NodeEndpointSetting]:
    _default: NodeEndpointSetting = NodeEndpointSetting(
        name="centre",
        endpoint="http://127.0.0.1:8800",
    )
    return [_default]


class AbstractHostServiceSetting(AbstractServiceSetting):
    """
    Abstract host service setting, an adapter in front of one or more nodes

    Attributes:
    ----------
        nodes (list[NodeEndpointSetting]): Nodes this host talks to, names must be unique

    """

    nodes: list[NodeEndpointSetting] = Field(
        default_factory=_default_nodes,
        description="[Optional] Nodes this host talks to",
        min_length=1,
    )

    @model_validator(mode="after")
    def _validate_nodes(self):
        _names = [n.name for n in self.nodes]
        if len(_names) != len(set(_names)):
            raise ValueError(f"{self.kind}: duplicate node names: {_names}")
        for _node in self.nodes:
            if _node.token is None and _node.secret is not None:
                _node.token = derive_host_token(_node.secret, self.kind)
        return self


class AccessUserSetting(IAbstractSetting):
    """
    One person allowed through the OIDC provider

    Attributes:
    ----------
        email (str): Email of the identity the provider verified, compared in lowercase
        name (str): Caller name in the logs and on the node, same shape as a token name

    """

    email: str = Field(
        ...,
        description="Email of the identity verified by the provider",
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    name: str = Field(
        ...,
        description="Caller name",
        pattern=r"^[a-z0-9][a-z0-9-]{0,31}$",
    )

    @field_validator("email")
    @classmethod
    def _lowercase_email(cls, value: str) -> str:
        return value.lower()


_TEAM_DOMAIN_PATTERN = r"^[a-z0-9][a-z0-9-]*\.cloudflareaccess\.com$"


def _resolve_issuer(
    kind: str,
    team_domain: str | None,
    issuer: str | None,
    jwks_url: str | None,
) -> tuple[str, str]:
    # A Cloudflare team domain stands for its issuer and keys,
    # any other provider gives both
    if team_domain is not None:
        _issuer: str = f"https://{team_domain}"
        _jwks_url: str = f"{_issuer}/cdn-cgi/access/certs"
        if (issuer, jwks_url) not in ((None, None), (_issuer, _jwks_url)):
            _msg = f"{kind}: team_domain already says the issuer and jwks_url, give one or the other"
            raise ValueError(_msg)
        return _issuer, _jwks_url

    if issuer is None or jwks_url is None:
        _msg = f"{kind}: give team_domain, or issuer and jwks_url"
        raise ValueError(_msg)

    for _name, _url in (("issuer", issuer), ("jwks_url", jwks_url)):
        if not _url.startswith("https://"):
            _msg = f"{kind}: {_name} must be an https URL"
            raise ValueError(_msg)

    # Compared with `iss` as it is
    # some providers end it with a slash
    return issuer, jwks_url


class AccessSetting(IAbstractSetting):
    """
    The OIDC provider in front of the host (Cloudflare Access, or any provider that signs JWTs)

    Cloudflare Access signs who the caller is in `Cf-Access-Jwt-Assertion`. Give its `team_domain`,
    or `issuer` and `jwks_url` for another provider. After validation `issuer` and `jwks_url` are
    always set.

    Attributes:
    ----------
        team_domain (str | None): Cloudflare team domain, `<team>.cloudflareaccess.com`
        issuer (str | None): Issuer (`iss`) of the tokens, an https URL
        jwks_url (str | None): Where the signing keys are published, an https URL
        audience (str): Audience (`aud`) of the application, a token minted for another application is rejected
        users (list[AccessUserSetting]): The identities allowed in, everyone else is rejected even when
            the provider let them through

    """

    team_domain: str | None = Field(
        default=None,
        description="[Optional] Cloudflare team domain, <team>.cloudflareaccess.com",
        pattern=_TEAM_DOMAIN_PATTERN,
    )
    issuer: str | None = Field(
        default=None,
        description="[Optional] Issuer of the tokens, https URL, instead of team_domain",
    )
    jwks_url: str | None = Field(
        default=None,
        description="[Optional] Where the signing keys are published, https URL, instead of team_domain",
    )
    audience: str = Field(
        ...,
        description="Audience of the application",
        min_length=16,
    )
    users: list[AccessUserSetting] = Field(
        ...,
        description="Identities allowed in",
        min_length=1,
    )

    @field_validator("team_domain")
    @classmethod
    def _lowercase_domain(
        cls,
        value: str | None,
    ) -> str | None:
        return value.lower() if value is not None else None

    @model_validator(mode="after")
    def _validate_issuer(self):
        _issuer, _jwks_url = _resolve_issuer(
            kind="access",
            team_domain=self.team_domain,
            issuer=self.issuer,
            jwks_url=self.jwks_url,
        )
        object.__setattr__(self, "issuer", _issuer)
        object.__setattr__(self, "jwks_url", _jwks_url)
        return self

    @model_validator(mode="after")
    def _validate_users(self):
        _emails = [u.email for u in self.users]
        if len(_emails) != len(set(_emails)):
            raise ValueError(f"access: duplicate user emails: {_emails}")
        return self


class SharedAccessSetting(IAbstractSetting):
    """
    The OIDC provider and the people allowed in, written once for every host

    Attributes:
    ----------
        team_domain (str | None):
            Cloudflare team domain, `<team>.cloudflareaccess.com`
        issuer (str | None):
            Issuer (`iss`) of the tokens, an https URL, instead of `team_domain`
        jwks_url (str | None):
            Where the signing keys are published, an https URL, instead of `team_domain`
        users (dict[str, str]):
            Caller name to email, the identities allowed in

    """

    team_domain: str | None = Field(
        default=None,
        description="[Optional] Cloudflare team domain, <team>.cloudflareaccess.com",
        pattern=_TEAM_DOMAIN_PATTERN,
    )
    issuer: str | None = Field(
        default=None,
        description="[Optional] Issuer of the tokens, https URL, instead of team_domain",
    )
    jwks_url: str | None = Field(
        default=None,
        description="[Optional] Where the signing keys are published, https URL, instead of team_domain",
    )
    users: dict[str, str] = Field(
        ...,
        description="Caller name to email",
        min_length=1,
    )

    @model_validator(mode="after")
    def _validate_issuer(self):
        _resolve_issuer(
            kind="access",
            team_domain=self.team_domain,
            issuer=self.issuer,
            jwks_url=self.jwks_url,
        )
        return self

    def resolve(
        self,
        audience: str,
    ) -> AccessSetting:
        _users: list[AccessUserSetting] = []
        for _name, _email in self.users.items():
            _access: AccessUserSetting = AccessUserSetting(
                email=_email,
                name=_name,
            )
            _users.append(_access)

        return AccessSetting(
            team_domain=self.team_domain,
            issuer=self.issuer,
            jwks_url=self.jwks_url,
            audience=audience,
            users=_users,
        )


def _normalize_public_hosts(value: list[str]) -> list[str]:
    _hosts: list[str] = []
    for _host in value:
        # Lowercase because browsers and proxies send the Host header lowercased
        _name: str = _host.strip().lower()
        if not _HOST_PATTERN.match(_name):
            _msg: str = f"public_hosts: '{_host}' is not a host name, use 'name' or 'name:port'"
            raise ValueError(_msg)
        if _name not in _hosts:
            _hosts.append(_name)
    return _hosts


class McpHostServiceSetting(AbstractHostServiceSetting):
    """
    MCP host service setting, MCP adapter in front of nodes

    Attributes:
    ----------
        kind (Literal[ServiceKind.MCPHOST]):
            Service kind, fixed as MCPHOST
        host (str):
            Listen host, loopback by default
        port (int):
            Listen port
        public_hosts (list[str]):
            Host names (optionally with port) clients reach this host by through a
            tunnel or proxy, the Host header of a request must be one of them or loopback
        auth (AuthSetting):
            Bearer tokens of the users of this host, one per device
        access (AccessSetting | None):
            Cloudflare Access in front of the host, when set a request carrying
            an Access assertion is authenticated by it, a request without one still needs a bearer token
        audience (str | None):
            AUD tag of this host's Access application, builds `access` from the shared one
        resource (str | None):
            Public https URL of the MCP endpoint exactly as clients enter it, needs `access`.
            The host then serves the OAuth protected resource metadata (RFC 9728, naming the issuer of `access`
            as authorization server) and a 401 points at it. Not needed behind Cloudflare Access, which does both.
        fanout_timeout_seconds (float):
            How long a tool that asks every node waits for the slow ones, a node
            that has not answered by then is reported as unreachable

    """

    kind: Literal[ServiceKind.MCPHOST] = ServiceKind.MCPHOST
    host: str = Field(
        default="127.0.0.1",
        description="[Optional] Listen host",
    )
    port: int = Field(
        default=8801,
        description="[Optional] Listen port",
        ge=1,
        le=65535,
    )
    public_hosts: list[str] = Field(
        default_factory=list,
        description="[Optional] Host names clients reach this host by through a tunnel or proxy",
    )
    auth: AuthSetting = Field(
        default_factory=AuthSetting,
        description="[Optional] Bearer tokens of the users",
    )
    access: AccessSetting | None = Field(
        default=None,
        description="[Optional] Cloudflare Access in front of the host",
    )
    audience: str | None = Field(
        default=None,
        description="[Optional] AUD tag of this host's Access application, the team and users come from the top-level `access`",
        min_length=16,
    )

    resource: str | None = Field(
        default=None,
        description="[Optional] Public https URL of the MCP endpoint as clients enter it, serves the OAuth protected resource metadata",
    )

    fanout_timeout_seconds: float = Field(
        default=10.0,
        description="[Optional] How long a tool that asks every node waits for the slow ones",
        gt=0,
    )

    @field_validator("public_hosts")
    @classmethod
    def _validate_public_hosts(
        cls,
        value: list[str],
    ) -> list[str]:
        return _normalize_public_hosts(value)

    @field_validator("resource")
    @classmethod
    def _validate_resource(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None
        _url = urlsplit(value)
        if _url.scheme != "https" or not _url.hostname or _url.query or _url.fragment:
            _msg: str = "resource: must be an https URL without query or fragment, as clients enter it"
            raise ValueError(_msg)
        return value


class WebHostServiceSetting(AbstractHostServiceSetting):
    """
    Web host service setting, web adapter in front of nodes

    Attributes:
    ----------
        kind (Literal[ServiceKind.WEBHOST]):
            Service kind, fixed as WEBHOST
        host (str):
            Listen host, loopback by default
        port (int):
            Listen port
        display_timezone (str):
            Timezone to display times in, e.g., "Australia/Sydney"
        public_hosts (list[str]):
            Host names browsers reach this host by through a tunnel or proxy,
            the Host header of a request must be one of them or loopback
        access (AccessSetting | None):
            Cloudflare Access in front of the host, when set a request carrying
            an Access assertion is signed in by it, a request without one is let in only from this machine (loopback)
        audience (str | None):
            AUD tag of this host's Access application, builds `access` from the shared one

    """

    kind: Literal[ServiceKind.WEBHOST] = ServiceKind.WEBHOST
    host: str = Field(
        default="127.0.0.1",
        description="[Optional] Listen host",
    )
    display_timezone: str = Field(
        default="UTC",
        description="[Optional] Timezone to display times in, e.g., 'Australia/Sydney'",
    )
    port: int = Field(
        default=8802,
        description="[Optional] Listen port",
        ge=1,
        le=65535,
    )
    public_hosts: list[str] = Field(
        default_factory=list,
        description="[Optional] Host names browsers reach this host by through a tunnel or proxy",
    )
    access: AccessSetting | None = Field(
        default=None,
        description="[Optional] Cloudflare Access in front of the host",
    )
    audience: str | None = Field(
        default=None,
        description="[Optional] AUD tag of this host's Access application, the team and users come from the top-level `access`",
        min_length=16,
    )

    @field_validator("display_timezone")
    @classmethod
    def _validate_display_timezone(
        cls,
        value: str,
    ) -> str:
        _name: str = value.strip()
        try:
            ZoneInfo(_name)
        except (ZoneInfoNotFoundError, ValueError) as _e:
            _msg: str = f"display_timezone: '{value}' is not an IANA timezone, e.g. 'Australia/Sydney'"
            raise ValueError(_msg) from _e
        return _name

    @field_validator("public_hosts")
    @classmethod
    def _validate_public_hosts(
        cls,
        value: list[str],
    ) -> list[str]:
        return _normalize_public_hosts(value)


class ServicesSetting(IAbstractSetting):
    """
    Services setting, the four fortress services keyed by kind (settings/services.yaml)

    Attributes:
    ----------
        access (SharedAccessSetting | None):
            Access team and people shared by the hosts, a host that sets
            `audience` gets its `access` from it
        machine (MachineServiceSetting):
            Machine service setting
        node (NodeServiceSetting):
            Node service setting
        mcphost (McpHostServiceSetting):
            MCP host service setting
        webhost (WebHostServiceSetting):
            Web host service setting

    """

    access: SharedAccessSetting | None = Field(
        default=None,
        description="[Optional] Cloudflare Access team and people, shared by the hosts",
    )

    machine: MachineServiceSetting = Field(
        default_factory=MachineServiceSetting,
        description="[Optional] Machine service configuration",
    )
    node: NodeServiceSetting = Field(
        default_factory=NodeServiceSetting,
        description="[Optional] Node service configuration",
    )
    mcphost: McpHostServiceSetting = Field(
        default_factory=McpHostServiceSetting,
        description="[Optional] MCP host service configuration",
    )
    webhost: WebHostServiceSetting = Field(
        default_factory=WebHostServiceSetting,
        description="[Optional] Web host service configuration",
    )

    @model_validator(mode="after")
    def _resolve_access(self):
        for _host in (self.mcphost, self.webhost):
            if _host.audience is None:
                continue
            if self.access is None:
                _msg: str = f"{_host.kind}: audience needs the top-level access (team_domain and users)"
                raise ValueError(_msg)
            _resolved: AccessSetting = self.access.resolve(_host.audience)
            # An exported setting carries both, so the same value is fine
            if _host.access is not None and _host.access != _resolved:
                _msg: str = f"{_host.kind}: set either audience or access, not both"
                raise ValueError(_msg)
            object.__setattr__(_host, "access", _resolved)
        return self

    def bind_local_node(
        self,
        name: str,
    ) -> None:
        """A host that gives no `nodes` reaches the node of this machine (`node`), named `name` like in system.yaml."""
        if self.node.host in ("0.0.0.0", "::"):
            _host_name = "127.0.0.1"
        else:
            _host_name = self.node.host

        # A node that serves HTTPS is reached with its own (self-signed) certificate as the only trust;
        # it has to name this address (SAN 127.0.0.1)
        _tls: bool = self.node.tls_certfile is not None
        for _host in (self.mcphost, self.webhost):
            if "nodes" in _host.model_fields_set:
                continue
            _token: SecretStr | None = None
            if self.node.secret is not None:
                _token = derive_host_token(self.node.secret, _host.kind)
            _host.nodes = [
                NodeEndpointSetting(
                    name=name,
                    endpoint=f"{'https' if _tls else 'http'}://{_host_name}:{self.node.port}",
                    secret=self.node.secret,
                    token=_token,
                    ca_file=self.node.tls_certfile,
                )
            ]
