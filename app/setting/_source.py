from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import Field

from app.internal.abstract.setting import IAbstractSetting
from app.internal.constant.sourceprovider import SourceProvider

SOURCE_NAME_PATTERN: str = r"^[A-Za-z0-9_]+$"


class AbstractSourceSetting(IAbstractSetting):
    """
    Abstract data source setting.

    Attributes:
    ----------
        name (str): The name of the data source.
        provider (SourceProvider): The data provider for the source.
        description (str): The description of the data source.
        provision_path (Path | str | None): The provision path for manual downloads.

    """

    name: str = Field(
        ...,
        description="[Required] The name of the data source.",
        pattern=SOURCE_NAME_PATTERN,
    )
    provider: SourceProvider = Field(
        ...,
        description="[discriminator] The data provider for the source.",
    )
    description: str = Field(
        default="",
        description="[Optional] The description of the data source.",
    )
    max_threads: int = Field(
        default=1,
        description="[Optional] The maximum number of threads to run datasets",
        ge=1,  # Minimum value for max_threads is 1
    )
    provision_path: Path | str | None = Field(
        default=None,
        description="[Optional] The provision path for manual downloads.",
    )


class ABSSourceSetting(AbstractSourceSetting):
    """
    ABS (Australia government) data source setting.

    Attributes:
    ----------
        name (str): The name of the data source.
        description (str): The description of the data source.
        timeout_seconds (float): The timeout of a single ABS API request in seconds (> 0).

    """

    # Inherited from AbstractSourceSetting
    # -- name: str
    # -- description: str
    # -- provision_path: Path | str | None
    provider: Literal[SourceProvider.ABS] = SourceProvider.ABS
    timeout_seconds: float = Field(
        default=60,
        description="[Optional] The timeout of a single ABS API request in seconds.",
        gt=0,
    )


class RBASourceSetting(AbstractSourceSetting):
    """
    RBA (Reserve Bank of Australia) data source setting.

    Attributes:
    ----------
        name (str): The name of the data source.
        description (str): The description of the data source.

    """

    # Inherited from AbstractSourceSetting
    # -- name: str
    # -- description: str
    # -- provision_path: Path | str | None
    provider: Literal[SourceProvider.RBA] = SourceProvider.RBA


class NSWVGSourceSetting(AbstractSourceSetting):
    """
    New South Wales Valuer General (NSW VG) data source setting.

    Attributes:
    ----------
        name (str): The name of the data source.
        description (str): The description of the data source.
        provision_path (Path | str | None): The provision path for manual downloads.

    """

    # Inherited from AbstractSourceSetting
    # -- name: str
    # -- description: str
    # -- provision_path: Path | str | None
    provider: Literal[SourceProvider.NSWVG] = SourceProvider.NSWVG


class AkshareSourceSetting(AbstractSourceSetting):
    provider: Literal[SourceProvider.AKSHARE] = SourceProvider.AKSHARE


class TushareSourceSetting(AbstractSourceSetting):
    """
    Tushare (China 3rd-party organization) data source setting.

    Attributes:
    ----------
        name (str): The name of the data source.
        description (str): The description of the data source.
        key (str): The API key for accessing the Tushare data source.
        session_ttl_hours (float): The Tushare session TTL in hours (> 0).

    """

    # Inherited from AbstractSourceSetting
    # -- name: str
    # -- description: str
    provider: Literal[SourceProvider.TUSHARE] = SourceProvider.TUSHARE
    key: str = Field(
        ...,
        description="[Required] The API key for accessing Tushare data source.",
    )
    session_ttl_hours: float = Field(
        default=0.5,
        description="[Optional] The time-to-live (TTL) for the Tushare session in hours.",
        gt=0,
    )


UnionSourceSetting = Annotated[
    Union[
        ABSSourceSetting,
        NSWVGSourceSetting,
        RBASourceSetting,
        AkshareSourceSetting,
        TushareSourceSetting,
    ],
    Field(discriminator="provider"),
]
