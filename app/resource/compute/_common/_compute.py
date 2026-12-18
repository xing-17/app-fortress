from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from app.internal.abstract.domain import IAbstractDomain
from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.platform import Platform
from app.internal.logstream.stream import LogStream
from app.resource.compute._common._run import ComputeRun
from app.resource.identity._common._factory import IdentityFactory
from app.resource.identity._common._identity import BaseIdentity
from app.setting._compute import COMPUTE_NAME_PATTERN, UnionComputeSetting
from app.setting._identity import UnionIdentitySetting


@dataclass(kw_only=True)
class BaseCompute(
    IAbstractDomain,
    ABC,
):
    """
    Base class for compute resources

    Subclasses declare `runtime` and `platform`, and implement `from_setting`, `_execute`, `_submit` and `_poll`.
    The runs are tracked in memory only, persisting them is the job of the protocol (event and run log).

    Attributes:
    ----------
        runtime (ComputeRuntime):
            Compute runtime, declared by the subclass
        platform (Platform):
            Compute operating platform, declared by the subclass

    Args:
    ----------
        name (str):
            Compute name, only letters, digits and underscores
        description (str):
            Compute description information
        log_stream (LogStream | None):
            Compute log stream, a stream named after the compute is used when omitted
        identity (BaseIdentity | None):
            Identity used to run the compute, narrowed and defaulted by the subclass

    Methods:
    ----------
        from_setting(setting: UnionComputeSetting, identity: BaseIdentity | None = None, log_stream: LogStream | None = None) -> BaseCompute:
            Create a compute instance from a setting,
            `identity` wins over the one of the setting, a name of the setting must be resolved by the caller
        execute(payload: dict[str, Any] | None = None, raise_on_error: bool = False) -> ComputeRun:
            Run synchronously and return the finished run, re-raising a failure if requested
        submit(payload: dict[str, Any] | None = None, raise_on_error: bool = False) -> ComputeRun:
            Start asynchronously and return the STARTED run, re-raising a submit failure if requested
        refresh(run: ComputeRun) -> ComputeRun:
            Poll the runtime and update the run once a terminal status is observed, poll errors propagate
        export() -> dict[str, Any]:
            Export as a dictionary, the identity is kept by its name

    Raises:
    ----------
        ValueError:
            When the name is invalid, the payload is not a JSON serializable dictionary,
            or `refresh` gets a run that is not a ComputeRun

    """

    # Enforced public class variables
    runtime: ClassVar[ComputeRuntime]
    platform: ClassVar[Platform]

    # Enforced instance variables
    name: str
    description: str = ""
    log_stream: LogStream | None = None
    identity: BaseIdentity | None = None

    def __post_init__(self) -> None:
        if not re.fullmatch(COMPUTE_NAME_PATTERN, self.name):
            _msg: str = f"Compute name '{self.name}' must match {COMPUTE_NAME_PATTERN}"
            raise ValueError(_msg)
        if self.log_stream is None:
            self.log_stream = LogStream(name=self.name)

    @classmethod
    @abstractmethod
    def from_setting(
        cls,
        setting: UnionComputeSetting,
        identity: BaseIdentity | None = None,
        log_stream: LogStream | None = None,
    ) -> BaseCompute: ...

    @staticmethod
    def _load_identity(
        setting: UnionIdentitySetting | str | None,
        identity: BaseIdentity | None = None,
    ) -> BaseIdentity | None:
        if identity is not None:
            return identity
        if setting is None:
            return None
        if isinstance(setting, str):
            _msg: str = f"Identity '{setting}' is a name, pass the resolved identity to from_setting"
            raise ValueError(_msg)
        return IdentityFactory.load(setting)

    @abstractmethod
    def _execute(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]: ...

    @abstractmethod
    def _submit(
        self,
        payload: dict[str, Any],
    ) -> str: ...

    @abstractmethod
    def _poll(
        self,
        run: ComputeRun,
    ) -> ComputeRun: ...

    def execute(
        self,
        payload: dict[str, Any] | None = None,
        raise_on_error: bool = False,
    ) -> ComputeRun:
        # Ensure the payload is properly initialized
        _payload: dict[str, Any] = self._ensure_payload(payload)
        self.log_stream.info(
            msg=f"Start execute compute '{self.name}'",
            metadata={"payload": payload},
        )

        # Create a new compute run instance
        _run: ComputeRun = ComputeRun(
            compute=self.name,
            runtime=self.runtime,
            payload=_payload,
        )
        self.log_stream.debug(f"Compute run '{_run.id}' created")

        try:
            _result: dict[str, Any] = self._execute(_payload)
            self.log_stream.info(
                msg=f"Execute compute '{self.name}' OK",
                metadata={"result": _result},
            )
        except Exception as e:
            self.log_stream.error(
                msg=f"Execute compute '{self.name}' fail",
                metadata={"exception": f"{type(e).__name__}: {e}"},
            )
            _run.fail(f"{type(e).__name__}: {e}")
            if raise_on_error:
                raise
            return _run
        _run.complete(_result)
        self.log_stream.info(f"Execute compute '{self.name}' complete")
        self.log_stream.info(
            msg=f"Execute complete with {_run.duration}s",
            metadata={"run": _run.export()},
        )
        return _run

    def submit(
        self,
        payload: dict[str, Any] | None = None,
        raise_on_error: bool = False,
    ) -> ComputeRun:
        # Ensure the payload is properly initialized
        _payload: dict[str, Any] = self._ensure_payload(payload)
        self.log_stream.info(
            msg=f"Start submit compute '{self.name}'",
            metadata={"payload": payload},
        )

        # Create a new compute run instance
        _run: ComputeRun = ComputeRun(
            compute=self.name,
            runtime=self.runtime,
            payload=_payload,
        )
        self.log_stream.debug(f"Compute run '{_run.id}' created")

        try:
            _external_id: str = self._submit(_payload)
            self.log_stream.info(
                msg=f"Submit compute '{self.name}' OK",
                metadata={"external_id": _external_id},
            )
        except Exception as e:
            self.log_stream.error(
                msg=f"Submit compute '{self.name}' fail",
                metadata={"exception": f"{type(e).__name__}: {e}"},
            )
            _run.fail(f"{type(e).__name__}: {e}")
            if raise_on_error:
                raise
            return _run
        _run.submit(_external_id)
        return _run

    def refresh(
        self,
        run: ComputeRun,
    ) -> ComputeRun:
        if not isinstance(run, ComputeRun):
            _msg: str = f"Run must be ComputeRun, got {type(run).__name__}"
            raise ValueError(_msg)

        _run: ComputeRun = run
        if _run.is_finished:
            return _run
        _run = self._poll(_run)
        self.log_stream.info(f"Compute run '{_run.id}' refreshed OK: '{_run.status}'")
        return _run

    def _ensure_payload(
        self,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if payload is None:
            _payload = {}
        elif not isinstance(payload, dict):
            _msg: str = "Payload must be a dictionary"
            raise ValueError(_msg)
        else:
            _payload = payload

        _payload = self._ensure_serialisable(_payload)
        return _payload

    def _ensure_serialisable(
        self,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            _dump: str = json.dumps(payload or {}, ensure_ascii=False)
            _payload = json.loads(_dump)
        except (TypeError, ValueError) as e:
            _msg: str = f"Payload must be serialisable: {e}"
            raise ValueError(_msg) from e
        return _payload

    def export(self) -> dict[str, Any]:
        _res: dict[str, Any] = super().export()
        _res["runtime"] = str(self.runtime)
        _res["platform"] = str(self.platform)
        _res.pop("log_stream", None)
        _res["identity"] = getattr(self.identity, "name", None)
        return _res
