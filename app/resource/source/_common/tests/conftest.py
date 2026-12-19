from __future__ import annotations

import logging

import pytest

from app.internal.logstream import LogStream
from app.resource._client.local.client import LocalObjectClient
from app.resource.source._common.tests.fakes.base import FakeSource
from app.resource.vault.object_storage import ObjectStorage


class RecordCollector(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def log_stream():
    _stream = LogStream(name="test_source", console_verbose=False)
    _stream.collector = RecordCollector()
    _stream.addHandler(_stream.collector)
    return _stream


@pytest.fixture
def source(log_stream):
    return FakeSource(name="src", log_stream=log_stream)


@pytest.fixture
def storage(tmp_path):
    return ObjectStorage(LocalObjectClient(tmp_path / "vault"))


@pytest.fixture
def bound_source(log_stream, storage):
    return FakeSource(name="src", log_stream=log_stream, storage=storage, owner="node1")
