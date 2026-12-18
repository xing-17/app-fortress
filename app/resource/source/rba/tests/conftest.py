from __future__ import annotations

import time

import pytest

from app.internal.logstream import LogStream
from app.resource.source.rba import RBASource


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    # Retry must not really sleep
    monkeypatch.setattr(time, "sleep", lambda _s: None)


@pytest.fixture
def log_stream():
    return LogStream(name="test_rba", console_verbose=False)


@pytest.fixture
def source(log_stream):
    return RBASource(name="rba", log_stream=log_stream)
