from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(
    kw_only=True,
    frozen=True,
)
class DRAMount:
    """
    One dataset as the query engine reads it: exactly these files, all inside the directory.

    Attributes:
    ----------
        name (str):
            `<vault>.<source>.<dataset>`.
        directory (str):
            Folder the files are in, ends with "/", the only place of the dataset the engine may read.
        files (tuple[str, ...]):
            URIs of the files of the compact snapshot.

    """

    name: str
    directory: str
    files: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.directory.endswith("/"):
            raise ValueError("DRAMount: directory must end with '/'")
        if not all(_f.startswith(self.directory) for _f in self.files):
            raise ValueError("DRAMount: every file must be inside the directory")


@dataclass(
    kw_only=True,
    frozen=True,
)
class DRASecret:
    """
    Credentials the engine uses for the objects under `scope`.

    Attributes:
    ----------
        scope (str):
            URI prefix.
        endpoint (str):
            Host of the S3 compatible API.
        region (str):
            Region.
        url_style (Literal["vhost", "path"]):
            Bucket addressing.
        use_ssl (bool):
            Default is True.
        key_id (str):
            Access key id.
        secret (str):
            Access key secret, never shown.
        session_token (str | None):
            Token of temporary credentials, never shown.

    """

    scope: str
    endpoint: str
    region: str
    url_style: Literal["vhost", "path"]
    use_ssl: bool = True
    key_id: str = field(default="", repr=False)
    secret: str = field(default="", repr=False)
    session_token: str | None = field(default=None, repr=False)
