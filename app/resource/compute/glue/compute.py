from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, ClassVar

from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.platform import Platform
from app.internal.logstream.stream import LogStream
from app.resource._client.glue.client import GlueClient
from app.resource.compute._common._compute import BaseCompute
from app.resource.compute._common._run import ComputeRun
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws import AWSIdentity
from app.setting._compute import GlueComputeSetting

# Glue JobRunState, the others (STARTING, RUNNING, STOPPING, WAITING) are still in flight
_SUCCEEDED: str = "SUCCEEDED"
_STOPPED: str = "STOPPED"
_FAILED: frozenset[str] = frozenset({"FAILED", "ERROR", "TIMEOUT", "EXPIRED"})

PAYLOAD_ARGUMENT: str = "--payload"


@dataclass(kw_only=True)
class GlueCompute(BaseCompute):
    """
    AWS Glue compute, starts a deployed job with StartJobRun and follows it with GetJobRun.

    The job script is written by the job owner, the payload is passed as the JSON job argument `--payload`.
    The library wheel and its extras are supplied by the job (`--additional-python-modules` or `--extra-py-files`).
    Glue returns no value, so the result of a completed run is the job run id, its state and its execution seconds,
    what the job did is in the run records of the vault.

    `submit` only starts the job run, its id is the `external_id`, so a run can be refreshed by any instance
    after a restart. `execute` starts the job run and polls until it ends, a job run that outlives
    `timeout_seconds` fails the run but keeps running in the cloud.
    A job whose concurrency is exhausted fails to start, which is a submit failure.

    Attributes:
    ----------
        runtime (ComputeRuntime):
            Runtime type, fixed as ComputeRuntime.GLUE
        platform (Platform):
            Platform type, fixed as Platform.AWS
        client (GlueClient):
            Glue client cached by region/identity/endpoint_url

    Args:
    ----------
        name (str):
            Compute name
        job_name (str):
            Glue job name
        region (str):
            Region of the job
        endpoint_url (str | None):
            Custom endpoint, default AWS
        timeout_seconds (float):
            Seconds `execute` waits for the job run to end, default 3600
        poll_seconds (float):
            Seconds between two polls of `execute`, default 10
        identity (AWSIdentity | AbstractIdentitySetting | str | None):
            AWS identity, default AWSIdentity.default()
        description (str):
            Description

    Methods:
    ----------
        from_setting(cls, setting: GlueComputeSetting) -> GlueCompute:
            Create a GlueCompute from a GlueComputeSetting.
        execute(payload: dict[str, Any] | None = None, raise_on_error: bool = False) -> ComputeRun:
            Start the job run and wait for it, SUCCEEDED completes the run, other end states fail it.
        submit(payload: dict[str, Any] | None = None, raise_on_error: bool = False) -> ComputeRun:
            Start the job run and return the STARTED run, run.external_id is the Glue job run id.
        refresh(run: ComputeRun) -> ComputeRun:
            Read the job run state, SUCCEEDED completes, STOPPED cancels, FAILED, ERROR, TIMEOUT and EXPIRED fail the run.
        export() -> dict[str, Any]:
            Export as a dictionary, identity keeps only its name.

    Example:
    ----------
        >>> compute = GlueCompute(name="glue_compact", job_name="fortress-job", region="us-east-1")
        >>> run = compute.submit({"action": "compact_dataset", "vault": "lake", "source": "abs", "dataset": "cpi"})
        >>> compute.refresh(run).status

    """

    # Enforced public class variables
    runtime: ClassVar[ComputeRuntime] = ComputeRuntime.GLUE
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    # [Inherited] name: str
    # [Inherited] description: str
    # [Inherited] log_stream: LogStream | None
    job_name: str
    region: str
    endpoint_url: str | None = None
    timeout_seconds: float = 3600
    poll_seconds: float = 10
    identity: AWSIdentity | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.job_name:
            raise ValueError("job_name must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than 0")
        if self.poll_seconds <= 0:
            raise ValueError("poll_seconds must be greater than 0")
        if self.identity is None:
            self.identity = AWSIdentity.default()

    @classmethod
    def from_setting(
        cls,
        setting: GlueComputeSetting,
        identity: BaseIdentity | None = None,
        log_stream: LogStream | None = None,
    ) -> GlueCompute:
        return cls(
            name=setting.name,
            job_name=setting.job_name,
            region=setting.region,
            endpoint_url=setting.endpoint_url,
            timeout_seconds=setting.timeout_seconds,
            poll_seconds=setting.poll_seconds,
            identity=cls._load_identity(setting.identity, identity),
            description=setting.description,
            log_stream=log_stream,
        )

    @property
    def client(self) -> GlueClient:
        return GlueClient.get_client(
            region=self.region,
            identity=self.identity,
            endpoint_url=self.endpoint_url,
        )

    def _submit(
        self,
        payload: dict[str, Any],
    ) -> str:
        _arguments: dict[str, str] = {
            PAYLOAD_ARGUMENT: json.dumps(
                payload,
                ensure_ascii=False,
            ),
        }
        return self.client.start_job_run(
            job_name=self.job_name,
            arguments=_arguments,
        )

    def _execute(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        _run_id: str = self._submit(payload)
        _deadline: float = time.monotonic() + self.timeout_seconds
        while True:
            _info: dict[str, Any] = self.client.get_job_run(job_name=self.job_name, run_id=_run_id)
            _state: str = _info["state"]
            if _state == _SUCCEEDED:
                return self._result(_info)
            if _state == _STOPPED:
                raise RuntimeError(f"Glue job '{self.job_name}' run '{_run_id}' stopped")
            if _state in _FAILED:
                raise RuntimeError(self._failure(_info))
            if time.monotonic() >= _deadline:
                _msg: str = f"Glue job '{self.job_name}' run '{_run_id}' still {_state} after {self.timeout_seconds}s"
                raise TimeoutError(_msg)
            time.sleep(self.poll_seconds)

    def _poll(
        self,
        run: ComputeRun,
    ) -> ComputeRun:
        _info: dict[str, Any] = self.client.get_job_run(self.job_name, run.external_id)
        _state: str = _info["state"]
        if _state == _SUCCEEDED:
            run.complete(result=self._result(_info))
        elif _state == _STOPPED:
            run.cancel()
        elif _state in _FAILED:
            run.fail(error=self._failure(_info))
        return run

    def _result(
        self,
        info: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "job_run_id": info["run_id"],
            "state": info["state"],
            "execution_seconds": info["execution_seconds"],
        }

    def _failure(
        self,
        info: dict[str, Any],
    ) -> str:
        _detail: str = f": {info['error']}" if info["error"] else ""
        return f"Glue job '{self.job_name}' run '{info['run_id']}' {info['state']}{_detail}"
