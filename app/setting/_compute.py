from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import Field

from app.internal.abstract.setting import IAbstractSetting
from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.platform import Platform
from app.setting._identity import (
    AliyunIdentitySetting,
    AWSIdentitySetting,
    LocalIdentitySetting,
)

COMPUTE_NAME_PATTERN: str = r"^[A-Za-z0-9_]+$"


class AbstractComputeSetting(IAbstractSetting):
    """
    Abstract compute setting.

    Attributes:
    ----------
        name (str): Compute name
        runtime (ComputeRuntime): Compute runtime type
        platform (Platform): Compute operating platform
        description (str): Compute description information

    """

    name: str = Field(
        ...,
        description="[Required] Compute name, only letters, digits and underscores",
        pattern=COMPUTE_NAME_PATTERN,
    )
    runtime: ComputeRuntime = Field(
        ...,
        description="[discriminator] Compute runtime",
    )
    platform: Platform = Field(
        ...,
        description="[Required] Compute platform",
    )
    description: str = Field(
        default="",
        description="[Optional] description of the compute",
    )


class PyEntrypointComputeSetting(AbstractComputeSetting):
    """
    Local Python entrypoint compute, runs `module:function` in the current or a child process.

    Attributes:
    ----------
        name (str): Compute name
        entrypoint (str): Importable function in `package.module:function` form
        platform (Literal[Platform.LOCAL]): Compute platform, fixed as LOCAL
        runtime (Literal[ComputeRuntime.PYENTRYPOINT]): Compute runtime, fixed as PYENTRYPOINT
        identity (LocalIdentitySetting | str | None): Local identity configuration or name
        description (str): Compute description information

    """

    # Inherited from AbstractComputeSetting
    # - description: str
    entrypoint: str = Field(
        ...,
        description="[Required] Importable function in `package.module:function` form",
    )
    identity: LocalIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] Local identity configuration or name",
    )
    platform: Literal[Platform.LOCAL] = Platform.LOCAL
    runtime: Literal[ComputeRuntime.PYENTRYPOINT] = ComputeRuntime.PYENTRYPOINT


class FCComputeSetting(AbstractComputeSetting):
    """
    阿里云函数计算(FC 3.0)计算资源，通过 InvokeFunction 调用已部署的函数。

    Attributes:
    ----------
        name (str): 计算资源名称
        function_name (str): FC 函数名称
        region (str): FC 函数所在区域
        qualifier (str): 函数版本或别名 (默认LATEST)
        in_vpc (bool): 是否在VPC内访问FC (默认False)
        timeout_seconds (float): 调用的读取超时秒数 (默认600)
        max_workers (int): submit 的本地最大并发调用数 (默认8)
        identity (AliyunIdentitySetting | str | None): 调用函数所使用的阿里云 Identity
        platform (Literal[Platform.ALIYUN]): 平台类型，固定为ALIYUN
        runtime (Literal[ComputeRuntime.FC]): 运行时类型，固定为FC
        description (str): 描述信息

    """

    # Inherited from AbstractComputeSetting
    # - description: str
    function_name: str = Field(
        ...,
        description="[Required] FC 函数名称",
    )
    region: str = Field(
        ...,
        description="[Required] FC 函数所在区域",
    )
    qualifier: str = Field(
        default="LATEST",
        description="[Optional] 函数版本或别名",
    )
    in_vpc: bool = Field(
        default=False,
        description="[Optional] 是否在VPC内访问FC",
    )
    timeout_seconds: float = Field(
        default=600,
        description="[Optional] 调用的读取超时秒数",
        gt=0,
    )
    max_workers: int = Field(
        default=8,
        description="[Optional] submit 的本地最大并发调用数",
        ge=1,
    )
    identity: AliyunIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] 阿里云身份用于调用函数",
    )
    platform: Literal[Platform.ALIYUN] = Platform.ALIYUN
    runtime: Literal[ComputeRuntime.FC] = ComputeRuntime.FC


class LambdaComputeSetting(AbstractComputeSetting):
    """
    AWS Lambda compute, invokes a deployed function through the Invoke API.

    Attributes:
    ----------
        name (str): Compute name
        function_name (str): Lambda function name or ARN
        region (str): Region of the function
        qualifier (str): Function version or alias (default $LATEST)
        endpoint_url (str | None): Custom endpoint, default AWS
        timeout_seconds (float): Read timeout of an invocation in seconds (default 600)
        max_workers (int): Max local concurrent invocations of submit (default 8)
        identity (AWSIdentitySetting | str | None): AWS identity used to invoke the function
        platform (Literal[Platform.AWS]): Platform type, fixed as AWS
        runtime (Literal[ComputeRuntime.LAMBDA]): Runtime type, fixed as LAMBDA
        description (str): Description

    """

    # Inherited from AbstractComputeSetting
    # - description: str
    function_name: str = Field(
        ...,
        description="[Required] Lambda function name or ARN",
    )
    region: str = Field(
        ...,
        description="[Required] Region of the function",
    )
    qualifier: str = Field(
        default="$LATEST",
        description="[Optional] Function version or alias",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[Optional] Custom endpoint, default AWS",
    )
    timeout_seconds: float = Field(
        default=600,
        description="[Optional] Read timeout of an invocation in seconds",
        gt=0,
    )
    max_workers: int = Field(
        default=8,
        description="[Optional] Max local concurrent invocations of submit",
        ge=1,
    )
    identity: AWSIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] AWS identity used to invoke the function",
    )
    platform: Literal[Platform.AWS] = Platform.AWS
    runtime: Literal[ComputeRuntime.LAMBDA] = ComputeRuntime.LAMBDA


class GlueComputeSetting(AbstractComputeSetting):
    """
    AWS Glue compute, starts a deployed job through the StartJobRun API and polls its state.

    Attributes:
    ----------
        name (str): Compute name
        job_name (str): Glue job name
        region (str): Region of the job
        endpoint_url (str | None): Custom endpoint, default AWS
        timeout_seconds (float): Seconds `execute` waits for the job run to end (default 3600)
        poll_seconds (float): Seconds between two polls of `execute` (default 10)
        identity (AWSIdentitySetting | str | None): AWS identity used to start the job
        platform (Literal[Platform.AWS]): Platform type, fixed as AWS
        runtime (Literal[ComputeRuntime.GLUE]): Runtime type, fixed as GLUE
        description (str): Description

    """

    # Inherited from AbstractComputeSetting
    # - description: str
    job_name: str = Field(
        ...,
        description="[Required] Glue job name",
    )
    region: str = Field(
        ...,
        description="[Required] Region of the job",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="[Optional] Custom endpoint, default AWS",
    )
    timeout_seconds: float = Field(
        default=3600,
        description="[Optional] Seconds execute waits for the job run to end",
        gt=0,
    )
    poll_seconds: float = Field(
        default=10,
        description="[Optional] Seconds between two polls of execute",
        gt=0,
    )
    identity: AWSIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] AWS identity used to start the job",
    )
    platform: Literal[Platform.AWS] = Platform.AWS
    runtime: Literal[ComputeRuntime.GLUE] = ComputeRuntime.GLUE


UnionComputeSetting = Annotated[
    Union[
        PyEntrypointComputeSetting,
        FCComputeSetting,
        LambdaComputeSetting,
        GlueComputeSetting,
    ],
    Field(discriminator="runtime"),
]
