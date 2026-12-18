from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import Field

from app.internal.abstract.setting import IAbstractSetting
from app.internal.constant.aliyunidentitytype import AliyunIdentityType
from app.internal.constant.awsidentitytype import AWSIdentityType
from app.internal.constant.platform import Platform

IDENTITY_NAME_PATTERN: str = r"^[A-Za-z0-9_]+$"


class AbstractIdentitySetting(IAbstractSetting):
    """
    Abstract identity setting.

    Attributes:
    ----------
        name (str): Identity name
        platform (Platform): Identity platform type

    """

    name: str = Field(
        ...,
        description="[Required] Identity name",
        pattern=IDENTITY_NAME_PATTERN,
    )
    platform: Platform = Field(
        ...,
        description="[discriminator] Identity platform type",
    )


class AliyunIdentitySetting(AbstractIdentitySetting):
    """
    阿里云Identity设置。

    Attributes:
    ----------
        name (str): Identity名称
        type (AliyunIdentityType): 阿里云Identity类型
        access_key_id (str | None): 阿里云Access Key ID
        osenv_access_key_id (str | None): 阿里云Access Key ID环境变量名
        access_key_secret (str | None): 阿里云Access Key Secret
        osenv_access_key_secret (str | None): 阿里云Access Key Secret环境变量名
        region (str | None): 阿里云region
        osenv_region (str | None): 阿里云region环境变量名

    """

    # Inherited from AbstractIdentitySetting
    # -- name: str
    type: AliyunIdentityType = Field(
        default=AliyunIdentityType.CHAIN,
        description="[Optional] 阿里云Identity类型",
    )
    access_key_id: str | None = Field(
        default=None,
        description="[Optional] 阿里云Access Key ID",
    )
    osenv_access_key_id: str | None = Field(
        default=None,
        description="[Optional] 阿里云Access Key ID环境变量名",
    )
    access_key_secret: str | None = Field(
        default=None,
        description="[Optional] 阿里云Access Key Secret",
    )
    osenv_access_key_secret: str | None = Field(
        default=None,
        description="[Optional] 阿里云Access Key Secret环境变量名",
    )
    region: str | None = Field(
        default=None,
        description="[Optional] 阿里云region",
    )
    osenv_region: str | None = Field(
        default=None,
        description="[Optional] 阿里云region环境变量名",
    )
    platform: Literal[Platform.ALIYUN] = Platform.ALIYUN


class AWSIdentitySetting(AbstractIdentitySetting):
    """
    AWS Identity setting.

    Attributes:
    ----------
        name (str): Identity name
        type (AWSIdentityType): AWS identity type
        access_key_id (str | None): AWS access key ID
        osenv_access_key_id (str | None): Env var name holding the access key ID
        secret_access_key (str | None): AWS secret access key
        osenv_secret_access_key (str | None): Env var name holding the secret access key
        session_token (str | None): AWS session token for temporary credentials
        osenv_session_token (str | None): Env var name holding the session token
        region (str | None): AWS region
        osenv_region (str | None): Env var name holding the region

    """

    # Inherited from AbstractIdentitySetting
    # -- name: str
    type: AWSIdentityType = Field(
        default=AWSIdentityType.CHAIN,
        description="[Optional] AWS identity type",
    )
    access_key_id: str | None = Field(
        default=None,
        description="[Optional] AWS access key ID",
    )
    osenv_access_key_id: str | None = Field(
        default=None,
        description="[Optional] Env var name holding the AWS access key ID",
    )
    secret_access_key: str | None = Field(
        default=None,
        description="[Optional] AWS secret access key",
    )
    osenv_secret_access_key: str | None = Field(
        default=None,
        description="[Optional] Env var name holding the AWS secret access key",
    )
    session_token: str | None = Field(
        default=None,
        description="[Optional] AWS session token for temporary credentials",
    )
    osenv_session_token: str | None = Field(
        default=None,
        description="[Optional] Env var name holding the AWS session token",
    )
    region: str | None = Field(
        default=None,
        description="[Optional] AWS region",
    )
    osenv_region: str | None = Field(
        default=None,
        description="[Optional] Env var name holding the AWS region",
    )
    platform: Literal[Platform.AWS] = Platform.AWS


class LocalIdentitySetting(AbstractIdentitySetting):
    """
    Local Identity setting.

    Attributes:
    ----------
        name (str): Identity name

    """

    # Inherited from AbstractIdentitySetting
    # -- name: str
    platform: Literal[Platform.LOCAL] = Platform.LOCAL


UnionIdentitySetting = Annotated[
    Union[
        LocalIdentitySetting,
        AliyunIdentitySetting,
        AWSIdentitySetting,
    ],
    Field(discriminator="platform"),
]
