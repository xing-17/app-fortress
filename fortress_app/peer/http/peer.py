from __future__ import annotations

import ssl
from datetime import datetime
from typing import Any, ClassVar
from urllib.parse import quote

import httpx

from fortress_app.dra import DRABusyError, DRAQueryError, DRAQueryTimeoutError, DRARejectedError
from fortress_app.errors import NodeBadRequestError, NodeNotFoundError, PeerUnauthorizedError, PeerUnavailableError
from fortress_app.peer._common import BasePeer
from fortress_app.setting import PeerSetting


class HttpPeer(BasePeer):
    """
    Another node over its `/internal` routes, the node secret is the bearer and the caller is named.

    Args:
    ----------
        setting (PeerSetting):
            Where it is and how to get in.
        client (httpx.Client | None):
            Ready-made client, for tests.

    Errors:
    ----------
        What the node answered is raised as the error it raised, a node that did not answer as
        PeerUnavailableError, refused credentials as PeerUnauthorizedError.

    """

    # ---------- Class variables ----------
    # Above the node's wait for a running query, so the node answers first
    _timeout_seconds: ClassVar[float] = 90.0
    _connect_seconds: ClassVar[float] = 10.0
    _named: ClassVar[dict[str, type[Exception]]] = {
        _e.__name__: _e
        for _e in (
            NodeBadRequestError,
            NodeNotFoundError,
            DRARejectedError,
            DRAQueryError,
            DRAQueryTimeoutError,
            DRABusyError,
        )
    }

    # ---------- Instance variables ----------
    _headers: dict[str, str]
    _client: httpx.Client
    _owns_client: bool

    def __init__(
        self,
        setting: PeerSetting,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(
            setting.name,
            setting.description,
            setting.endpoint.rstrip("/"),
        )
        self._headers = {
            **{_k: _v.get_secret_value() for _k, _v in setting.headers.items()},
            "Authorization": f"Bearer {setting.secret.get_secret_value()}",
        }
        self._owns_client = client is None
        _verify: ssl.SSLContext | bool = True
        if setting.ca_file or setting.ca_pem:
            _verify = ssl.create_default_context(cafile=setting.ca_file, cadata=setting.ca_pem)
        self._client = client or httpx.Client(
            base_url=self.endpoint,
            timeout=httpx.Timeout(self._timeout_seconds, connect=self._connect_seconds),
            verify=_verify,
        )

    # ---------- Public methods ----------
    def status(self) -> dict[str, Any]:
        return self._send("GET", "/internal/status")

    def datasets(self) -> list[dict[str, Any]]:
        return self._send("GET", "/internal/datasets")

    def dataset(
        self,
        vault: str,
        source: str,
        dataset: str,
    ) -> dict[str, Any]:
        return self._send("GET", self._dataset_path(vault, source, dataset))

    def runs(
        self,
        vault: str,
        source: str,
        dataset: str,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        return self._send(
            "GET",
            f"{self._dataset_path(vault, source, dataset)}/runs",
            params={"status": status, "limit": limit},
        )

    def run(
        self,
        vault: str,
        source: str,
        dataset: str,
        run_id: str,
    ) -> dict[str, Any]:
        return self._send("GET", f"{self._dataset_path(vault, source, dataset)}/runs/{quote(run_id, safe='')}")

    def submit_query(
        self,
        caller: str,
        sql: str,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        return self._send(
            "POST",
            "/internal/query",
            body={"sql": sql, "page_rows": page_rows},
            caller=caller,
        )

    def fetch_query(
        self,
        caller: str,
        query_id: str,
        cursor: int = 0,
        page_rows: int | None = None,
    ) -> dict[str, Any]:
        return self._send(
            "GET",
            f"/internal/query/{quote(query_id, safe='')}",
            params={"cursor": cursor, "page_rows": page_rows},
            caller=caller,
        )

    def task_logs(
        self,
        function: str,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self._send(
            "GET",
            f"/internal/tasks/{quote(function, safe='')}/logs",
            params={
                "since": since.isoformat() if since else None,
                "until": until.isoformat() if until else None,
                "limit": limit,
            },
        )

    def logs(
        self,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self._send("GET", "/internal/logs", params={"limit": limit})

    def machine_snapshots(
        self,
        hours: float | None = None,
    ) -> list[dict[str, Any]]:
        return self._send("GET", "/internal/machine/snapshots", params={"hours": hours})

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    # ---------- Private methods ----------
    @staticmethod
    def _dataset_path(
        vault: str,
        source: str,
        dataset: str,
    ) -> str:
        return f"/internal/datasets/{quote(vault, safe='')}/{quote(source, safe='')}/{quote(dataset, safe='')}"

    def _send(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        caller: str | None = None,
    ) -> Any:
        _headers: dict[str, str] = dict(self._headers)
        if caller:
            _headers["X-Fortress-Caller"] = caller
        try:
            _response: httpx.Response = self._client.request(
                method,
                path,
                params={_k: _v for _k, _v in (params or {}).items() if _v is not None},
                json=body,
                headers=_headers,
            )
        except httpx.TimeoutException as e:
            raise PeerUnavailableError(f"node {self.name} did not answer in time") from e
        except httpx.HTTPError as e:
            raise PeerUnavailableError(f"node {self.name} is unreachable") from e

        # A redirect is a login page of the gateway in front of the node
        if _response.status_code in (401, 403) or _response.is_redirect:
            raise PeerUnauthorizedError(f"node {self.name} refused the credentials")
        try:
            _body: Any = _response.json()
        except ValueError:
            raise PeerUnavailableError(f"node {self.name} did not answer with JSON") from None
        if _response.status_code == 200:
            return _body
        _error: str = str(_body.get("error", "")) if isinstance(_body, dict) else ""
        if _error in self._named:
            raise self._named[_error](str(_body.get("message", _error)))
        raise PeerUnavailableError(f"node {self.name} failed with status {_response.status_code}")
