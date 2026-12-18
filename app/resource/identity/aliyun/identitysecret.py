from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from app.internal.abstract.domain import secret_field
from app.internal.constant.platform import Platform
from app.resource.identity._common._identitysecret import BaseIdentitySecret


@dataclass(kw_only=True, frozen=True)
class AliyunIdentitySecret(BaseIdentitySecret):
    """
    Aliyun 密钥，由 AliyunIdentity.as_secret() 实时获取

    Attributes:
    ----------
        platform (Platform):
            平台类型，固定为Platform.ALIYUN

    Args:
    ----------
        access_key_id (str):
            阿里云 Access Key ID
        access_key_secret (str):
            阿里云 Access Key Secret
        security_token (str | None):
            STS 临时凭证的 Security Token，长期 AK 为 None

    Example:
    ----------
        >>> secret = AliyunIdentitySecret(access_key_id="AKIDEXAMPLE", access_key_secret="secretvalue")
        >>> secret.access_key_secret
        'secretvalue'

    """

    # Enforced public class variables
    platform: ClassVar[Platform] = Platform.ALIYUN

    # Enforced instance variables
    access_key_id: str
    access_key_secret: str = secret_field()
    security_token: str | None = secret_field(default=None)
