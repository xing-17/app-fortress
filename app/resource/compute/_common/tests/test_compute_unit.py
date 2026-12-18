from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from app.internal.constant.computeruntime import ComputeRuntime
from app.internal.constant.computestatus import ComputeStatus
from app.internal.constant.platform import Platform
from app.internal.logstream import LogStream
from app.resource.compute._common._compute import BaseCompute
from app.resource.compute._common._run import ComputeRun
from app.resource.identity.local.identity import LocalIdentity
from app.setting._identity import LocalIdentitySetting


@dataclass(kw_only=True)
class _FakeCompute(BaseCompute):
    runtime = ComputeRuntime.PYENTRYPOINT
    platform = Platform.LOCAL

    @classmethod
    def from_setting(cls, setting, identity=None, log_stream=None) -> "_FakeCompute":
        return cls(name=setting.name, identity=cls._load_identity(setting.identity, identity), log_stream=log_stream)

    def _execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("boom"):
            raise RuntimeError("boom")
        return {"echo": payload}

    def _submit(self, payload: dict[str, Any]) -> str:
        if payload.get("boom"):
            raise RuntimeError("boom")
        return "ext-1"

    def _poll(self, run: ComputeRun) -> ComputeRun:
        run.complete({"polled": True})
        return run


def _make_compute(name: str = "demo", **kwargs) -> _FakeCompute:
    return _FakeCompute(name=name, **kwargs)


class TestBaseComputeConstruction:
    def test_invalid_name_raises_value_error(self):
        with pytest.raises(ValueError, match="Compute name"):
            _make_compute(name="bad-name")

    def test_log_stream_defaults_to_stream_named_after_compute(self):
        _c = _make_compute()
        assert isinstance(_c.log_stream, LogStream)
        assert _c.log_stream.name == "demo"

    def test_given_log_stream_is_kept(self):
        _stream = LogStream(name="given", console_verbose=False)
        assert _make_compute(log_stream=_stream).log_stream is _stream

    def test_name_is_required(self):
        with pytest.raises(TypeError):
            _FakeCompute()

    def test_base_is_abstract(self):
        assert BaseCompute.__abstractmethods__ == {"from_setting", "_execute", "_submit", "_poll"}


class TestLoadIdentity:
    def test_given_identity_wins(self):
        _given = LocalIdentity(name="given")
        _setting = LocalIdentitySetting(name="in_setting")
        assert BaseCompute._load_identity(_setting, _given) is _given

    def test_none_stays_none(self):
        assert BaseCompute._load_identity(None) is None

    def test_name_must_be_resolved_by_the_caller(self):
        with pytest.raises(ValueError, match="resolved identity"):
            BaseCompute._load_identity("some_name")

    def test_inline_setting_is_loaded(self):
        _identity = BaseCompute._load_identity(LocalIdentitySetting(name="inline"))
        assert isinstance(_identity, LocalIdentity)
        assert _identity.name == "inline"


class TestBaseComputeExecute:
    def test_success_returns_completed_run(self):
        _run = _make_compute().execute({"a": 1})
        assert _run.status == ComputeStatus.COMPLETED
        assert _run.result == {"echo": {"a": 1}}
        assert _run.compute == "demo"

    def test_none_payload_becomes_empty_dict(self):
        assert _make_compute().execute().payload == {}

    def test_failure_is_returned_and_not_raised_by_default(self):
        _run = _make_compute().execute({"boom": True})
        assert _run.status == ComputeStatus.FAILED
        assert _run.error == "RuntimeError: boom"

    def test_failure_raises_when_requested(self):
        with pytest.raises(RuntimeError):
            _make_compute().execute({"boom": True}, raise_on_error=True)

    def test_non_dict_payload_raises_value_error(self):
        with pytest.raises(ValueError):
            _make_compute().execute(["x"])  # type: ignore[arg-type]

    def test_non_serialisable_payload_raises_value_error(self):
        with pytest.raises(ValueError):
            _make_compute().execute({"x": object()})


class TestBaseComputeSubmit:
    def test_success_returns_started_run_with_external_id(self):
        _run = _make_compute().submit({"a": 1})
        assert _run.status == ComputeStatus.STARTED
        assert _run.external_id == "ext-1"

    def test_failure_is_returned_and_not_raised_by_default(self):
        _run = _make_compute().submit({"boom": True})
        assert _run.status == ComputeStatus.FAILED
        assert _run.error == "RuntimeError: boom"

    def test_failure_raises_when_requested(self):
        with pytest.raises(RuntimeError):
            _make_compute().submit({"boom": True}, raise_on_error=True)


class TestBaseComputeRefresh:
    def test_refresh_updates_the_run_to_a_terminal_status(self):
        _c = _make_compute()
        _refreshed = _c.refresh(_c.submit())
        assert _refreshed.status == ComputeStatus.COMPLETED
        assert _refreshed.result == {"polled": True}

    def test_refresh_finished_run_does_not_poll(self):
        _c = _make_compute()
        _run = _c.execute()
        assert _c.refresh(_run).result == {"echo": {}}

    def test_refresh_invalid_type_raises_value_error(self):
        with pytest.raises(ValueError):
            _make_compute().refresh("run-id")  # type: ignore[arg-type]


class TestBaseComputeExport:
    def test_export_has_identity_name_and_class_variables(self):
        _res = _make_compute(identity=LocalIdentity(name="me")).export()
        assert _res["name"] == "demo"
        assert _res["runtime"] == "pyentrypoint"
        assert _res["platform"] == "local"
        assert _res["identity"] == "me"
        assert "log_stream" not in _res
