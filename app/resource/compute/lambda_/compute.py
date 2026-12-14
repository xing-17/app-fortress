from __future__ import annotations

import json
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, ClassVar

from pydantic import Field, PrivateAttr, model_validator

from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.platform import Platform
from app.internal.util.frn import IFrn
from app.internal.util.id import IID
from app.resource._client.lambda_.client import LambdaClient
from app.resource._global.identities import GlobalIdentities
from app.resource.compute._common._compute import BaseCompute
from app.resource.compute._common._run import ComputeRun
from app.resource.identity._common._identity import BaseIdentity
from app.resource.identity.aws import AWSIdentity
from app.setting._compute import LambdaComputeSetting
from app.setting._identity import AbstractIdentitySetting


class LambdaCompute(BaseCompute):
    """
    AWS Lambda compute, invokes a deployed function through the Invoke API.

    The function should run the same Fortress code as local and rebuild the resources it needs itself.
    The payload is the JSON request body and the function must return a JSON object (dict),
    the same entry contract as PyEntrypointCompute.

    Lambda invocations are synchronous here, `execute` waits for the result on the current thread
    and `submit` hands the same call to a local thread pool. A synchronous invoke is never retried by the client,
    so a timeout does not run the function twice, but the function may still be running in the cloud.
    A submitted run is tracked only by the instance that submitted it, after a restart refresh marks it FAILED.
    Pending invocations are awaited when the process exits.

    Attributes:
    ----------
        runtime (ComputeRuntime):
            Runtime type, fixed as ComputeRuntime.LAMBDA
        platform (Platform):
            Platform type, fixed as Platform.AWS
        client (LambdaClient):
            Lambda client cached by region/identity/endpoint_url/timeout_seconds
        frn (str):
            Compute FRN

    Args:
    ----------
        name (str):
            Compute name
        function_name (str):
            Lambda function name or ARN
        region (str):
            Region of the function
        qualifier (str):
            Function version or alias, default $LATEST
        endpoint_url (str | None):
            Custom endpoint, default AWS
        timeout_seconds (float):
            Read timeout of an invocation in seconds, default 600
        max_workers (int):
            Max local concurrent invocations of submit, default 8
        identity (AWSIdentity | AbstractIdentitySetting | str | None):
            AWS identity, default AWSIdentity.default()
        description (str):
            Description
        store (BaseStore | AbstractStoreSetting | str | None):
            Store recording the run results
        tags (dict[str, str]):
            Tags

    Methods:
    ----------
        from_setting(cls, setting: LambdaComputeSetting) -> LambdaCompute:
            Create a LambdaCompute from a LambdaComputeSetting.
        execute(payload: dict[str, Any] | None = None, raise_on_error: bool = False) -> ComputeRun:
            Invoke the function synchronously, the response body goes to run.result as a JSON object.
            A function error is recorded as FAILED and re-raised when raise_on_error.
        submit(payload: dict[str, Any] | None = None, raise_on_error: bool = False) -> ComputeRun:
            Invoke the function on a local thread pool and return the run at once,
            run.external_id is the token for local tracking.
        refresh(run: ComputeRun | str) -> ComputeRun:
            Update the run to COMPLETED or FAILED once the invocation ended, the result is the returned JSON object.
        export() -> dict[str, Any]:
            Export as a dictionary, identity keeps only its name.

    Example:
    ----------
        >>> compute = LambdaCompute(name="lambda_fetch", function_name="fortress-run", region="us-east-1")
        >>> run = compute.submit({"source": "tushare_prod", "dataset": "tradedates"})
        >>> compute.refresh(run).status

    """

    # Enforced public class variables
    runtime: ClassVar[ComputeRuntime] = ComputeRuntime.LAMBDA
    platform: ClassVar[Platform] = Platform.AWS

    # Enforced instance variables
    # [Inherited] name: str
    # [Inherited] description: str
    # [Inherited] tags: dict[str, str]
    function_name: str = Field(
        ...,
        description="[Required] Lambda function name or ARN",
        min_length=1,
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
    identity: AWSIdentity | AbstractIdentitySetting | str | None = Field(
        default=None,
        description="[Optional] AWS identity used to invoke the function",
    )

    # Enforced private instance variables
    _pool: ThreadPoolExecutor | None = PrivateAttr(default=None)
    _futures: dict[str, Future[dict[str, Any]]] = PrivateAttr(default_factory=dict)
    _lock: threading.RLock = PrivateAttr(default_factory=threading.RLock)

    @model_validator(mode="after")
    def _derive_identity(self) -> "LambdaCompute":
        _identity: BaseIdentity = GlobalIdentities.resolve(
            value=self.identity,
            default=AWSIdentity.default(),
            platform=Platform.AWS,
        )
        object.__setattr__(self, "identity", _identity)
        return self

    @classmethod
    def from_setting(
        cls,
        setting: LambdaComputeSetting,
    ) -> LambdaCompute:
        return cls(
            name=setting.name,
            function_name=setting.function_name,
            region=setting.region,
            qualifier=setting.qualifier,
            endpoint_url=setting.endpoint_url,
            timeout_seconds=setting.timeout_seconds,
            max_workers=setting.max_workers,
            identity=setting.identity,
            description=setting.description,
            store=setting.store,
            log_stream=setting.log,
            max_run_records=setting.max_run_records,
            tags=setting.tags,
        )

    @property
    def client(self) -> LambdaClient:
        return LambdaClient.get_client(
            region=self.region,
            identity=self.identity,
            endpoint_url=self.endpoint_url,
            timeout_seconds=self.timeout_seconds,
        )

    @property
    def frn(self) -> str:
        return IFrn.resolve(
            [
                "compute",
                f"platform={self.platform}",
                f"runtime={self.runtime}",
                f"region={self.region}",
                f"function={self.function_name}",
                f"name={self.name}",
            ]
        )

    def _execute(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        _bytes: bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        _name: str = self.function_name
        _res: dict[str, Any] = self.client.invoke(
            function_name=_name,
            payload=_bytes,
            qualifier=self.qualifier,
        )
        _reserr: str | None = _res.get("error")
        if _reserr:
            raise RuntimeError(f"Lambda function '{_name}' failed: {_reserr}")
        _body: dict[str, Any] = _res.get("body", {})
        return _body

    def _submit(
        self,
        payload: dict[str, Any],
    ) -> str:
        _token: str = IID.generate_id(prefix="lambda", length=32)
        with self._lock:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(
                    max_workers=self.max_workers,
                    thread_name_prefix=f"lambda_{self.name}",
                )
            self._futures[_token] = self._pool.submit(self._execute, payload)
        return _token

    def refresh(
        self,
        run: ComputeRun | str,
    ) -> ComputeRun:
        # poll and record under one lock, so concurrent refreshes cannot record conflicting outcomes
        with self._lock:
            return super().refresh(run)

    def _poll(
        self,
        run: ComputeRun,
    ) -> ComputeRun:
        _external_id: str = run.external_id
        _future: Future[dict[str, Any]] | None = self._futures.get(_external_id)
        if _future is None:
            _stored: ComputeRun | None = self.lookup(run.id)
            if _stored is not None and _stored.is_finished:
                return _stored
            # not submitted by this instance or lost across a restart
            run.fail(error="Invocation not found")
            return run

        if not _future.done():
            return run

        self._futures.pop(_external_id, None)
        try:
            run.complete(result=_future.result())
        except Exception as e:
            run.fail(error=f"{type(e).__name__}: {e}")
        return run
