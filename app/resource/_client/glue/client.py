from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any

from botocore.client import BaseClient
from botocore.config import Config

from app.resource.identity.aws import AWSIdentity


class GlueClient:
    """
    AWS Glue client on boto3, limited to starting a job run and reading its state.

    Attributes:
    ----------
        client (BaseClient):
            Lazily created and cached boto3 Glue client, credentials are refreshed by the identity's session

    Args:
    ----------
        region (str):
            Region of the job
        identity (AWSIdentity):
            AWS identity used to authenticate Glue
        endpoint_url (str | None):
            Custom endpoint, default AWS

    Methods:
    ----------
        get_client(region, identity, endpoint_url=None) -> GlueClient:
            Get or create an instance from the process-wide LRU cache.
        start_job_run(job_name, arguments) -> str:
            Start a run and return its id, a start is never retried by the client.
        get_job_run(job_name, run_id) -> dict[str, Any]:
            Read the run, `state` is the Glue JobRunState and `error` the failure message if any.
        reset() -> None:
            Clear the process-wide instance cache (for test isolation).

    Example:
    ----------
        >>> client = GlueClient.get_client(region="us-east-1", identity=AWSIdentity.default())
        >>> _id = client.start_job_run("fortress-run", {"--payload": "{}"})
        >>> client.get_job_run("fortress-run", _id)["state"]

    """

    _cache: OrderedDict[tuple[str, str | None, str], "GlueClient"] = OrderedDict()
    _cache_lock = threading.RLock()
    _cache_max_size: int = 20

    @classmethod
    def get_client(
        cls,
        region: str,
        identity: AWSIdentity,
        endpoint_url: str | None = None,
    ) -> "GlueClient":
        _key = (region, endpoint_url, identity.sha256())
        with cls._cache_lock:
            _hit: GlueClient | None = cls._cache.get(_key)
            if _hit is not None:
                cls._cache.move_to_end(_key)
                return _hit

            _instance: GlueClient = GlueClient(
                region=region,
                identity=identity,
                endpoint_url=endpoint_url,
            )
            cls._cache[_key] = _instance
            if len(cls._cache) > cls._cache_max_size:
                cls._cache.popitem(last=False)
            return _instance

    @classmethod
    def reset(cls) -> None:
        with cls._cache_lock:
            cls._cache.clear()

    def __init__(
        self,
        region: str,
        identity: AWSIdentity,
        endpoint_url: str | None = None,
    ) -> None:
        self.region: str = region
        self.identity: AWSIdentity = identity
        self.endpoint_url: str | None = endpoint_url
        self._client: BaseClient | None = None
        self._client_lock: threading.RLock = threading.RLock()

    @property
    def client(self) -> BaseClient:
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = self.identity.get_client(
                        "glue",
                        region=self.region,
                        endpoint_url=self.endpoint_url,
                        # A retried start could run the job twice
                        config=Config(retries={"max_attempts": 0}),
                    )
        return self._client

    def start_job_run(
        self,
        job_name: str,
        arguments: dict[str, str],
    ) -> str:
        _res: dict[str, Any] = self.client.start_job_run(
            JobName=job_name,
            Arguments=arguments,
        )
        return str(_res["JobRunId"])

    def get_job_run(
        self,
        job_name: str,
        run_id: str,
    ) -> dict[str, Any]:
        _res: dict[str, Any] = self.client.get_job_run(
            JobName=job_name,
            RunId=run_id,
        )
        _run: dict[str, Any] = _res.get("JobRun", {})
        return {
            "run_id": run_id,
            "state": str(_run.get("JobRunState", "")),
            "error": _run.get("ErrorMessage") or None,
            "execution_seconds": _run.get("ExecutionTime"),
        }
