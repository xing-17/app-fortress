from __future__ import annotations

import json
import time
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.computestatus import ComputeStatus
from app.internal.constant.platform import Platform
from app.internal.logstream import LogStream
from app.resource._client.glue.client import GlueClient
from app.resource.compute._common._compute import BaseCompute
from app.resource.compute._common._run import ComputeRun
from app.resource.compute.glue import GlueCompute
from app.resource.identity.aws import AWSIdentity
from app.setting._compute import GlueComputeSetting

_clients: dict[str, MagicMock] = {}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.setattr(GlueClient, "get_client", classmethod(lambda cls, **_kw: _clients["current"]))
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    yield
    _clients.clear()


def _info(state: str, error: str | None = None, run_id: str = "jr_1") -> dict[str, Any]:
    return {"run_id": run_id, "state": state, "error": error, "execution_seconds": 7}


def _make(client: MagicMock, **kwargs: Any) -> GlueCompute:
    _clients["current"] = client
    return GlueCompute(
        name="demo", job_name="fortress-job", region="us-east-1", identity=AWSIdentity.default(), **kwargs
    )


def _client(*states: dict[str, Any]) -> MagicMock:
    _c = MagicMock()
    _c.start_job_run.return_value = "jr_1"
    _c.get_job_run.side_effect = list(states)
    return _c


class TestConstruction:
    def test_class_variables(self):
        assert GlueCompute.runtime == ComputeRuntime.GLUE
        assert GlueCompute.platform == Platform.AWS

    def test_is_a_base_compute(self):
        assert isinstance(_make(MagicMock()), BaseCompute)

    def test_defaults(self):
        _compute = _make(MagicMock())
        assert (_compute.endpoint_url, _compute.timeout_seconds, _compute.poll_seconds) == (None, 3600, 10)

    def test_default_identity(self):
        _compute = GlueCompute(name="demo", job_name="job", region="us-east-1")
        assert _compute.identity.name == AWSIdentity.default().name

    def test_empty_job_name_is_rejected(self):
        with pytest.raises(ValueError):
            GlueCompute(name="demo", job_name="", region="us-east-1")

    @pytest.mark.parametrize("field", ["timeout_seconds", "poll_seconds"])
    def test_non_positive_bounds_are_rejected(self, field):
        with pytest.raises(ValueError):
            GlueCompute(name="demo", job_name="job", region="us-east-1", **{field: 0})


class TestFromSetting:
    def test_copies_fields(self):
        _setting = GlueComputeSetting(
            name="demo",
            job_name="job",
            region="eu-west-1",
            endpoint_url="http://127.0.0.1:5000",
            timeout_seconds=30,
            poll_seconds=2,
            description="d",
        )
        _compute = GlueCompute.from_setting(_setting)
        assert (_compute.job_name, _compute.region, _compute.endpoint_url) == (
            "job",
            "eu-west-1",
            "http://127.0.0.1:5000",
        )
        assert (_compute.timeout_seconds, _compute.poll_seconds, _compute.description) == (30, 2, "d")

    def test_identity_and_log_stream_are_passed_through(self):
        _identity = AWSIdentity(name="given")
        _stream = LogStream(name="given", console_verbose=False)
        _setting = GlueComputeSetting(name="demo", job_name="job", region="us-east-1")
        _compute = GlueCompute.from_setting(_setting, identity=_identity, log_stream=_stream)
        assert _compute.identity is _identity
        assert _compute.log_stream is _stream

    def test_identity_name_must_be_resolved_by_the_caller(self):
        _setting = GlueComputeSetting(name="demo", job_name="job", region="us-east-1", identity="some_name")
        with pytest.raises(ValueError, match="resolved identity"):
            GlueCompute.from_setting(_setting)


class TestExecute:
    def test_waits_until_succeeded(self):
        _c = _client(_info("STARTING"), _info("RUNNING"), _info("SUCCEEDED"))
        _run = _make(_c).execute({"vault": "v"})
        assert _run.status == ComputeStatus.COMPLETED
        assert _run.result == {"job_run_id": "jr_1", "state": "SUCCEEDED", "execution_seconds": 7}
        _kwargs = _c.start_job_run.call_args.kwargs
        assert _kwargs["job_name"] == "fortress-job"
        assert json.loads(_kwargs["arguments"]["--payload"]) == {"vault": "v"}

    def test_payload_keeps_non_ascii_characters(self):
        _c = _client(_info("SUCCEEDED"))
        _make(_c).execute({"name": "数据"})
        assert "数据" in _c.start_job_run.call_args.kwargs["arguments"]["--payload"]

    @pytest.mark.parametrize("state", ["FAILED", "ERROR", "TIMEOUT", "EXPIRED", "STOPPED"])
    def test_end_states_other_than_succeeded_fail_the_run(self, state):
        _run = _make(_client(_info(state, "boom"))).execute()
        assert _run.status == ComputeStatus.FAILED
        assert "jr_1" in _run.error

    def test_error_message_is_kept(self):
        assert "boom" in _make(_client(_info("FAILED", "boom"))).execute().error

    def test_gives_up_after_the_timeout(self):
        _c = MagicMock()
        _c.start_job_run.return_value = "jr_1"
        _c.get_job_run.return_value = _info("RUNNING")
        _run = _make(_c, timeout_seconds=0.001).execute()
        assert _run.status == ComputeStatus.FAILED
        assert "RUNNING" in _run.error

    def test_start_failure_fails_the_run(self):
        _c = MagicMock()
        _c.start_job_run.side_effect = RuntimeError("ConcurrentRunsExceeded")
        _run = _make(_c).execute()
        assert _run.status == ComputeStatus.FAILED
        assert "ConcurrentRunsExceeded" in _run.error

    def test_raise_on_error(self):
        with pytest.raises(RuntimeError):
            _make(_client(_info("FAILED"))).execute(raise_on_error=True)


class TestSubmit:
    def test_returns_started_run_with_the_job_run_id(self):
        _c = _client()
        _run = _make(_c).submit({"a": 1})
        assert _run.status == ComputeStatus.STARTED
        assert _run.external_id == "jr_1"
        _c.get_job_run.assert_not_called()

    def test_start_failure_is_recorded(self):
        _c = MagicMock()
        _c.start_job_run.side_effect = RuntimeError("denied")
        _run = _make(_c).submit()
        assert _run.status == ComputeStatus.FAILED
        assert "denied" in _run.error

    @pytest.mark.parametrize("state", ["STARTING", "RUNNING", "STOPPING", "WAITING"])
    def test_refresh_keeps_a_run_in_flight(self, state):
        _compute = _make(_client(_info(state)))
        assert _compute.refresh(_compute.submit()).status == ComputeStatus.STARTED

    def test_refresh_completes_on_succeeded(self):
        _compute = _make(_client(_info("SUCCEEDED")))
        _run = _compute.refresh(_compute.submit())
        assert _run.status == ComputeStatus.COMPLETED
        assert _run.result["job_run_id"] == "jr_1"

    @pytest.mark.parametrize("state", ["FAILED", "ERROR", "TIMEOUT", "EXPIRED"])
    def test_refresh_fails_on_failure_states(self, state):
        _compute = _make(_client(_info(state, "boom")))
        _run = _compute.refresh(_compute.submit())
        assert _run.status == ComputeStatus.FAILED
        assert "boom" in _run.error

    def test_refresh_cancels_on_stopped(self):
        _compute = _make(_client(_info("STOPPED")))
        assert _compute.refresh(_compute.submit()).status == ComputeStatus.CANCELLED

    def test_another_instance_can_refresh_after_a_restart(self):
        _lost = ComputeRun(compute="demo", runtime=ComputeRuntime.GLUE, external_id="jr_9")
        _c = _client(_info("SUCCEEDED", run_id="jr_9"))
        assert _make(_c).refresh(_lost).status == ComputeStatus.COMPLETED
        assert _c.get_job_run.call_args.args == ("fortress-job", "jr_9")

    def test_finished_run_is_not_polled_again(self):
        _c = _client(_info("SUCCEEDED"))
        _compute = _make(_c)
        _run = _compute.refresh(_compute.submit())
        _compute.refresh(_run)
        assert _c.get_job_run.call_count == 1


class TestExport:
    def test_identity_is_exported_by_name(self):
        assert _make(MagicMock()).export()["identity"] == "aws_default_identity"
