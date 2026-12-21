from __future__ import annotations

from ._compute import (
    FCComputeSetting,
    GlueComputeSetting,
    LambdaComputeSetting,
    PyEntrypointComputeSetting,
    UnionComputeSetting,
)
from ._identity import (
    AliyunIdentitySetting,
    AWSIdentitySetting,
    LocalIdentitySetting,
    UnionIdentitySetting,
)
from ._log import LogSetting
from ._source import (
    ABSSourceSetting,
    AkshareSourceSetting,
    NSWVGSourceSetting,
    RBASourceSetting,
    TushareSourceSetting,
    UnionSourceSetting,
)
from ._vault import (
    LocalVaultSetting,
    OSSVaultSetting,
    S3VaultSetting,
    UnionVaultSetting,
)
from .system import (
    SystemLogSetting,
    SystemSetting,
)

__all__ = [
    "FCComputeSetting",
    "GlueComputeSetting",
    "LambdaComputeSetting",
    "PyEntrypointComputeSetting",
    "UnionComputeSetting",
    "AliyunIdentitySetting",
    "AWSIdentitySetting",
    "LocalIdentitySetting",
    "UnionIdentitySetting",
    "LogSetting",
    "ABSSourceSetting",
    "NSWVGSourceSetting",
    "RBASourceSetting",
    "AkshareSourceSetting",
    "TushareSourceSetting",
    "UnionSourceSetting",
    "LocalVaultSetting",
    "OSSVaultSetting",
    "S3VaultSetting",
    "UnionVaultSetting",
    "SystemLogSetting",
    "SystemSetting",
]
