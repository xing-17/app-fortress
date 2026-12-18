from __future__ import annotations

import logging
import threading

from app.internal.logstream import LogStream
from app.protocol.constant.constant import EventLevel
from app.resource.source._common._run_events import RunEvents


def _stream() -> LogStream:
    return LogStream(name="events_test", console_verbose=False)


class TestRunEvents:
    def test_warning_and_error_become_events_in_order(self):
        _log = _stream()
        with RunEvents(_log) as _events:
            _log.warning("careful")
            _log.error("broken")
        assert [(_e.level, _e.code, _e.message) for _e in _events.events] == [
            (EventLevel.WARNING, "log_warning", "careful"),
            (EventLevel.ERROR, "log_error", "broken"),
        ]

    def test_info_and_debug_are_not_events(self):
        _log = _stream()
        _log.setLevel(logging.DEBUG)
        with RunEvents(_log) as _events:
            _log.info("fine")
            _log.debug("noise")
        assert _events.events == []

    def test_metadata_code_and_partition_fill_the_event(self):
        _log = _stream()
        with RunEvents(_log) as _events:
            _log.error("bad item", metadata={"code": "item_failed", "partition": "date=2026-01-05"})
        _event = _events.events[0]
        assert (_event.code, _event.partition) == ("item_failed", "date=2026-01-05")

    def test_event_time_is_aware(self):
        _log = _stream()
        with RunEvents(_log) as _events:
            _log.warning("x")
        assert _events.events[0].ts.tzinfo is not None

    def test_handler_is_removed_on_exit_even_after_an_error(self):
        _log = _stream()
        _before = list(_log.handlers)
        try:
            with RunEvents(_log):
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        assert _log.handlers == _before

    def test_records_of_other_threads_are_ignored(self):
        _log = _stream()
        with RunEvents(_log) as _events:
            _thread = threading.Thread(target=lambda: _log.warning("other thread"))
            _thread.start()
            _thread.join()
            _log.warning("mine")
        assert [_e.message for _e in _events.events] == ["mine"]

    def test_events_is_a_copy(self):
        _log = _stream()
        with RunEvents(_log) as _events:
            _log.warning("x")
            _events.events.clear()
            assert len(_events.events) == 1
