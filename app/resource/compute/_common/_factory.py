from __future__ import annotations

from importlib import import_module
from types import ModuleType

from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.logstream.stream import LogStream
from app.resource.compute._common._compute import BaseCompute
from app.resource.identity._common._identity import BaseIdentity
from app.setting._compute import UnionComputeSetting


class ComputeFactory:
    """
    Factory class for compute instances by runtime type.

    Attributes:
    ----------
        _registry (dict[ComputeRuntime, str]):
            A mapping of runtime types to their `module:class` paths, imported lazily.

    Methods:
    ----------
        get(runtime: ComputeRuntime | str) -> type[BaseCompute]:
            Resolve and return the compute class registered for the given runtime
        load(setting: UnionComputeSetting, identity: BaseIdentity | None = None, log_stream: LogStream | None = None) -> BaseCompute:
            Construct a compute instance from a setting using the resolved class

    Raises:
    ----------
        ValueError:
            When no compute is registered for the runtime
        TypeError:
            When the registered target is not a subclass of BaseCompute

    Example:
    ----------
        >>> klass = ComputeFactory.get(ComputeRuntime.PYENTRYPOINT)
        >>> instance = klass(
        ...     name="local_fetch",
        ...     entrypoint="app.entrypoint:run_dataset",
        ... )

    """

    # Registry mapping runtime types to their corresponding module and class paths.
    _registry: dict[ComputeRuntime, str] = {
        ComputeRuntime.PYENTRYPOINT: "app.resource.compute.pyentrypoint.compute:PyEntrypointCompute",
        ComputeRuntime.FC: "app.resource.compute.fc.compute:FCCompute",
        ComputeRuntime.LAMBDA: "app.resource.compute.lambda_.compute:LambdaCompute",
        ComputeRuntime.GLUE: "app.resource.compute.glue.compute:GlueCompute",
    }

    @classmethod
    def get(
        cls,
        runtime: ComputeRuntime | str,
    ) -> type[BaseCompute]:
        _target: str | None = cls._registry.get(runtime)
        if not _target:
            _msg: str = f"No compute registered for runtime {runtime}"
            raise ValueError(_msg)

        # Dynamically import the module and callable class
        _module_path, _klass_name = _target.split(":")
        _module: ModuleType = import_module(_module_path)
        _klass: type[BaseCompute] = getattr(_module, _klass_name)

        # Ensure imported class is a subclass of BaseCompute
        if not isinstance(_klass, type):
            _msg: str = f"Expecting class, got {_klass!r}."
            raise TypeError(_msg)
        if not issubclass(_klass, BaseCompute):
            _msg: str = f"Expecting subclass of BaseCompute, got {_klass!r}."
            raise TypeError(_msg)
        return _klass

    @classmethod
    def load(
        cls,
        setting: UnionComputeSetting,
        identity: BaseIdentity | None = None,
        log_stream: LogStream | None = None,
    ) -> BaseCompute:
        _klass: type[BaseCompute] = cls.get(setting.runtime)
        return _klass.from_setting(
            setting,
            identity=identity,
            log_stream=log_stream,
        )
