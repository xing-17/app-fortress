from __future__ import annotations

import pytest

from app.service.node.dra import DRARejectedError
from app.service.node.service.errors import NodeBusyError, NodeUnavailableError

from .conftest import HTML, JSON


def _column(name, complete=1.0, nulls=0):
    return {
        "name": name,
        "type": "DOUBLE",
        "complete_rate": complete,
        "null_count": nulls,
        "unique_count": 5,
        "duplicate_count": 1,
        "is_all_null": False,
        "is_constant": False,
        "is_unique": False,
    }


def _qualities():
    _first = {
        "height": 100,
        "width": 2,
        "complete_rows": 90,
        "duplicate_rows": 2,
        "created_at": 5.0,
        "columns": [_column("px", 0.9, 10), _column("vol")],
    }
    _clean = {**_first, "complete_rows": 100, "duplicate_rows": 0, "columns": [_column("px"), _column("vol")]}
    return [
        {"assetfile": {"name": "a", "partitions": {"date": "d1"}, "modified_at": 3.0}, "quality": _first},
        {"assetfile": {"name": "b", "partitions": {"date": "d2"}, "modified_at": 2.0}, "quality": None},
        {"assetfile": {"name": "c", "partitions": {"date": "d3"}, "modified_at": 1.0}, "quality": _clean},
    ]


class TestSidebar:
    def test_home_lists_the_nodes_only(self, web):
        _text = web.get("/", headers=HTML).text
        assert 'href="/n/centre"' in _text
        assert 'href="/n/ghost"' in _text
        assert "Sources" not in _text
        assert "item on" in _text

    def test_node_scope_shows_sources_and_datasets(self, web):
        _text = web.get("/n/centre", headers=HTML).text
        assert 'href="/n/centre/query"' in _text
        assert 'href="/n/centre/d/src/alpha"' in _text
        assert 'id="s-src"' in _text

    def test_current_dataset_is_marked(self, web):
        _text = web.get("/n/centre/d/src/alpha", headers=HTML).text
        assert "item leaf on" in _text
        assert '<details class="src" open>' in _text

    def test_query_is_marked(self, web):
        assert 'class="item on" href="/n/centre/query"' in web.get("/n/centre/query", headers=HTML).text

    def test_a_node_that_cannot_list_still_renders_the_page(self, web, fake):
        fake.list_sources = lambda: (_ for _ in ()).throw(NodeUnavailableError("lost"))
        assert web.get("/n/centre/query", headers=HTML).status_code == 200


class TestHome:
    def test_lists_every_node_with_its_state(self, web):
        _res = web.get("/", headers=HTML)
        assert _res.status_code == 200
        assert "2 nodes" in _res.text
        assert "centre" in _res.text
        assert "ghost" in _res.text
        assert "unreachable" in _res.text
        assert "1 running" in _res.text

    def test_shows_machine_and_counts(self, web):
        _text = web.get("/", headers=HTML).text
        assert "<polyline" in _text
        assert "cpu" in _text
        assert "4.0 GB / 16.0 GB" in _text

    def test_a_node_that_cannot_list_still_shows(self, web, fake):
        fake.raises = None
        fake.list_sources = lambda: (_ for _ in ()).throw(NodeUnavailableError("node lost"))
        _res = web.get("/", headers=HTML)
        assert _res.status_code == 200
        assert "node lost" in _res.text


class TestNode:
    def test_lists_sources_with_their_datasets(self, web):
        _res = web.get("/n/centre", headers=HTML)
        assert _res.status_code == 200
        assert "src" in _res.text
        assert "/n/centre/d/src/alpha" in _res.text
        assert "Alpha dataset" in _res.text

    def test_extra_source_fields_show_without_a_change(self, web, fake):
        fake.sources = [{"name": "src", "provider": "fake", "vault": "local-vault", "datasets": ["alpha"]}]
        assert "local-vault" in web.get("/n/centre", headers=HTML).text

    def test_node_links_to_machine(self, web):
        assert 'href="/n/centre/machine"' in web.get("/n/centre", headers=HTML).text

    def test_unknown_node_is_404(self, web):
        _res = web.get("/n/nope", headers=HTML)
        assert _res.status_code == 404
        assert "not served" in _res.text

    def test_node_down_is_a_502_page(self, web):
        _res = web.get("/n/ghost", headers=HTML)
        assert _res.status_code == 502

    def test_logs_as_json(self, web, fake):
        fake.logs = [{"level": "INFO", "created_at": "2026-01-01T00:00:00+0000", "msg": "hi", "metadata": {}}]
        _res = web.get("/n/centre/s/src/logs", headers=JSON)
        assert _res.status_code == 200
        assert _res.json()[0]["msg"] == "hi"

    def test_logs_of_unknown_source_is_404(self, web):
        assert web.get("/n/centre/s/nope/logs", headers=JSON).status_code == 404

    def test_bad_log_limit_is_400(self, web):
        assert web.get("/n/centre/s/src/logs?limit=x", headers=JSON).status_code == 400


class TestLogsPage:
    _EVENT = {"level": "WARNING", "created_at": "2026-01-01T00:00:00+0000", "msg": "recovered 1 run", "metadata": {}}

    def test_shows_the_events_oldest_first(self, web, fake):
        fake.node_logs = [{**self._EVENT, "msg": "newer"}, {**self._EVENT, "msg": "older"}]
        _text = web.get("/n/centre/logs", headers=HTML).text
        assert _text.index("older") < _text.index("newer")
        assert "lv-WARNING" in _text

    def test_asks_for_a_bounded_number_of_events(self, web, fake):
        web.get("/n/centre/logs", headers=HTML)
        assert ("list_node_logs", (500,)) in fake.calls

    def test_no_events_is_said(self, web):
        assert "no log events" in web.get("/n/centre/logs", headers=HTML).text

    def test_system_log_is_a_switch_on_the_page(self, web, fake):
        fake.node_logs = [{**self._EVENT, "msg": "from node"}]
        fake.system_logs = [{**self._EVENT, "msg": "from system"}]
        _text = web.get("/n/centre/logs?log=system", headers=HTML).text
        assert "from system" in _text and "from node" not in _text
        assert ("list_system_logs", (500,)) in fake.calls
        assert "from node" in web.get("/n/centre/logs", headers=HTML).text

    def test_unknown_log_falls_back_to_the_node_log(self, web, fake):
        fake.node_logs = [{**self._EVENT, "msg": "from node"}]
        assert "from node" in web.get("/n/centre/logs?log=zzz", headers=HTML).text

    def test_a_node_that_cannot_list_logs_shows_why(self, web, fake):
        fake.list_node_logs = lambda limit=None: (_ for _ in ()).throw(NodeUnavailableError("lost"))
        _res = web.get("/n/centre/logs", headers=HTML)
        assert _res.status_code == 200
        assert "lost" in _res.text

    def test_is_marked_and_linked_in_the_sidebar(self, web):
        _text = web.get("/n/centre/logs", headers=HTML).text
        assert 'class="item on" href="/n/centre/logs"' in _text

    def test_node_down_is_a_502_page(self, web):
        assert web.get("/n/ghost/logs", headers=HTML).status_code == 502


class TestDisplayTimezone:
    @pytest.fixture
    def sydney(self, log, fake):
        from starlette.testclient import TestClient

        from app.service.webhost.service.service import WebHostService

        from .conftest import BASE, LOCAL, make_setting

        _service = WebHostService(make_setting(display_timezone="Australia/Sydney"), clients={"centre": fake})
        _service.start()
        with TestClient(_service.asgi_app(), base_url=BASE, client=LOCAL, follow_redirects=False) as _client:
            yield _client
        _service.stop()

    def test_page_times_use_the_setting(self, sydney, fake):
        fake.assetfiles = [
            {"name": "a.parquet", "partitions": {"date": "2024-01-01"}, "size": 1, "modified_at": 1_700_000_000.0},
        ]
        assert "2023-11-15 09:13:20 AEDT" in sydney.get("/n/centre/d/src/alpha", headers=HTML).text

    def test_log_times_use_the_setting(self, sydney, fake):
        fake.logs = [{"level": "INFO", "created_at": "2026-01-01T00:00:00+0000", "msg": "hi", "metadata": {}}]
        _res = sydney.get("/n/centre/s/src/logs", headers=JSON)
        assert _res.json()[0]["created_at"] == "2026-01-01 11:00:00 AEDT"

    def test_default_is_utc(self, web, fake):
        fake.logs = [{"level": "INFO", "created_at": "2026-01-01T00:00:00+0000", "msg": "hi", "metadata": {}}]
        _res = web.get("/n/centre/s/src/logs", headers=JSON)
        assert _res.json()[0]["created_at"] == "2026-01-01 00:00:00 UTC"

    def test_bad_timezone_is_rejected(self):
        from pydantic import ValidationError

        from .conftest import make_setting

        with pytest.raises(ValidationError):
            make_setting(display_timezone="Mars/Base")


class TestDataset:
    def test_header_and_partitions_tab(self, web, fake):
        fake.datasets[0]["partitions"] = ["date"]
        _res = web.get("/n/centre/d/src/alpha", headers=HTML)
        assert _res.status_code == 200
        assert "src.alpha" in _res.text
        assert "partitioned by" in _res.text
        assert "no assetfiles yet" in _res.text

    def test_partitions_are_listed_newest_first(self, web, fake):
        fake.assetfiles = [
            {"name": "a.parquet", "partitions": {"date": "2024-01-01"}, "size": 2048, "modified_at": 10.0},
            {"name": "b.parquet", "partitions": {"date": "2024-01-02"}, "size": 1024, "modified_at": 20.0},
        ]
        _text = web.get("/n/centre/d/src/alpha", headers=HTML).text
        assert "2024-01-01" in _text and "2024-01-02" in _text
        assert _text.index("b.parquet") < _text.index("a.parquet")
        assert "page 1 of" not in _text

    def test_partitions_do_not_read_the_whole_list(self, web, fake):
        web.get("/n/centre/d/src/alpha", headers=HTML)
        _names = [c[0] for c in fake.calls]
        assert "page_assetfiles" in _names
        assert "list_assetfiles" not in _names

    def test_partitions_are_paged_by_fifty(self, web, fake):
        fake.assetfiles = [
            {"name": f"f{i:03d}.parquet", "partitions": {"date": f"d{i:03d}"}, "size": 1, "modified_at": float(i)}
            for i in range(120)
        ]
        _first = web.get("/n/centre/d/src/alpha", headers=HTML).text
        assert "page 1 of 3" in _first
        assert "f119.parquet" in _first and "f070.parquet" in _first
        assert "f069.parquet" not in _first
        _last = web.get("/n/centre/d/src/alpha?tab=partitions&page=3", headers=HTML).text
        assert "page 3 of 3" in _last
        assert "f019.parquet" in _last and "f000.parquet" in _last
        assert "f020.parquet" not in _last

    def test_page_past_the_end_shows_the_last_page(self, web, fake):
        fake.assetfiles = [
            {"name": f"f{i:03d}.parquet", "partitions": {"date": f"d{i}"}, "size": 1, "modified_at": float(i)}
            for i in range(60)
        ]
        assert "page 2 of 2" in web.get("/n/centre/d/src/alpha?page=99", headers=HTML).text

    def test_bad_page_falls_back_to_the_first(self, web, fake):
        fake.assetfiles = [
            {"name": f"f{i:03d}.parquet", "partitions": {"date": f"d{i}"}, "size": 1, "modified_at": float(i)}
            for i in range(60)
        ]
        assert "page 1 of 2" in web.get("/n/centre/d/src/alpha?page=x", headers=HTML).text
        assert "page 1 of 2" in web.get("/n/centre/d/src/alpha?page=-4", headers=HTML).text

    def test_partition_stats_on_demand(self, web, fake):
        fake.assetfiles = [
            {"name": "a.parquet", "partitions": {"date": "2024-01-01"}, "size": 2048, "modified_at": 10.0},
            {"name": "b.parquet", "partitions": {"date": "2024-01-02"}, "size": 1024, "modified_at": 20.0},
        ]
        _res = web.get("/n/centre/d/src/alpha/stats?tab=partitions", headers=JSON)
        assert _res.status_code == 200
        _html = _res.json()["html"]
        assert "3.0 KB" in _html
        assert "2024-01-01" in _html and "2024-01-02" in _html

    def test_quality_tab(self, web, fake):
        fake.qualities = _qualities()
        _text = web.get("/n/centre/d/src/alpha?tab=quality", headers=HTML).text
        assert "1 column with nulls" in _text
        assert "2 duplicate rows" in _text
        assert "90.0%" in _text
        assert "no metadata" in _text
        assert "clean" in _text
        assert "list_qualities" not in [c[0] for c in fake.calls]

    def test_quality_is_paged(self, web, fake):
        _one = _qualities()[0]
        fake.qualities = [
            {**_one, "assetfile": {"name": f"f{i:03d}", "partitions": {"date": f"d{i:03d}"}, "modified_at": float(i)}}
            for i in range(75)
        ]
        _text = web.get("/n/centre/d/src/alpha?tab=quality", headers=HTML).text
        assert "page 1 of 2" in _text
        assert "d074" in _text and "d025" in _text
        assert "d024" not in _text

    def test_quality_stats_on_demand(self, web, fake):
        fake.qualities = _qualities()
        _res = web.get("/n/centre/d/src/alpha/stats?tab=quality", headers=JSON)
        assert _res.status_code == 200
        _html = _res.json()["html"]
        assert "<dt>records</dt><dd>3</dd>" in _html
        assert "<dt>no metadata</dt><dd>1</dd>" in _html

    def test_stats_of_another_tab_is_400(self, web):
        assert web.get("/n/centre/d/src/alpha/stats?tab=runs", headers=JSON).status_code == 400

    def test_quality_all_null_column_is_a_problem(self, web, fake):
        _bad = _qualities()[0]
        _bad["quality"]["columns"][0]["is_all_null"] = True
        fake.qualities = [_bad]
        _text = web.get("/n/centre/d/src/alpha?tab=quality", headers=HTML).text
        assert "1 all-null column" in _text
        assert "q-bad" in _text

    def test_definitions_tab(self, web, fake):
        fake.definitions = [
            {
                "fingerprint": "abcdef0123456789",
                "columns": [{"name": "px", "type": "DOUBLE", "description": "Closing price", "unit": "CNY"}],
                "partitions": [{"date": "d1"}],
            }
        ]
        _text = web.get("/n/centre/d/src/alpha?tab=definitions", headers=HTML).text
        assert "abcdef012345" in _text
        assert "px" in _text
        assert "DOUBLE" in _text
        assert "Closing price" in _text
        assert "CNY" in _text

    def test_runs_tab(self, web):
        _text = web.get("/n/centre/d/src/alpha?tab=runs", headers=HTML).text
        assert "run_0" in _text
        assert "success" in _text
        assert "run dataset" in _text

    def test_started_run_is_polled(self, web, fake):
        fake.runs = [{"id": "run_9", "status": "running", "started_at": 1.0, "duration": 1.0}]
        assert (
            'data-poll="/n/centre/d/src/alpha/runs/run_9"'
            in web.get("/n/centre/d/src/alpha?tab=runs", headers=HTML).text
        )

    def test_unknown_tab_falls_back(self, web):
        assert web.get("/n/centre/d/src/alpha?tab=zzz", headers=HTML).status_code == 200

    def test_unknown_dataset_is_404(self, web):
        assert web.get("/n/centre/d/src/nope", headers=HTML).status_code == 404


class TestRuns:
    def test_submit_runs_the_dataset_and_audits(self, web, fake, log):
        _res = web.post("/n/centre/d/src/alpha/runs", json={"params": {"date": "2024-01-01"}})
        assert _res.status_code == 202
        assert _res.json()["id"] == "run_1"
        assert ("submit_dataset_run", ("src", "alpha", {"date": "2024-01-01"})) in fake.calls
        _meta = log.info.call_args.kwargs["metadata"]
        assert _meta["user"] == "local"
        assert _meta["dataset"] == "src.alpha"

    def test_submit_without_a_body(self, web, fake):
        assert web.post("/n/centre/d/src/alpha/runs").status_code == 202
        assert ("submit_dataset_run", ("src", "alpha", None)) in fake.calls

    def test_submit_with_a_body_that_is_not_json(self, web):
        _res = web.post("/n/centre/d/src/alpha/runs", content=b"{nope", headers={"Content-Type": "application/json"})
        assert _res.status_code == 400

    def test_busy_node_is_503_with_its_message(self, web, fake):
        fake.raises = NodeBusyError("Dataset 'src.alpha' is already running")
        _res = web.post("/n/centre/d/src/alpha/runs")
        assert _res.status_code == 503
        assert _res.json() == {"error": "NodeBusyError", "message": "Dataset 'src.alpha' is already running"}

    def test_poll_a_run(self, web, fake):
        fake.run = {"id": "run_1", "status": "success", "height": 1, "width": 1}
        _res = web.get("/n/centre/d/src/alpha/runs/run_1", headers=JSON)
        assert _res.status_code == 200
        assert _res.json()["status"] == "success"
        assert ("get_dataset_run", ("src", "alpha", "run_1")) in fake.calls


class TestQuery:
    def test_page_lists_the_tables(self, web):
        _text = web.get("/n/centre/query", headers=HTML).text
        assert 'data-table="src.alpha"' in _text

    def test_query_returns_the_result(self, web, fake, log):
        _res = web.post("/n/centre/query", json={"sql": "SELECT a FROM src.alpha"})
        assert _res.status_code == 200
        _body = _res.json()
        assert _body["columns"] == ["a"]
        assert _body["rows"] == [[1]]
        assert ("query", ("SELECT a FROM src.alpha",)) in fake.calls
        # The host is one identity on the node, a caller would be refused for a token that cannot delegate
        assert fake.callers == [None]
        assert log.info.call_args.kwargs["metadata"]["user"] == "local"

    @pytest.mark.parametrize("body", [{}, {"sql": ""}, {"sql": "   "}, {"sql": 5}])
    def test_empty_sql_is_400(self, web, body):
        assert web.post("/n/centre/query", json=body).status_code == 400

    def test_too_long_sql_is_400(self, web):
        assert web.post("/n/centre/query", json={"sql": "x" * 100_001}).status_code == 400

    def test_rejected_sql_shows_the_nodes_message(self, web, fake):
        fake.raises = DRARejectedError("only SELECT is allowed")
        _res = web.post("/n/centre/query", json={"sql": "DROP TABLE x"})
        assert _res.status_code == 400
        assert _res.json()["message"] == "only SELECT is allowed"

    def test_unexpected_error_hides_the_detail(self, web, fake, log):
        fake.raises = RuntimeError("secret detail")
        _res = web.post("/n/centre/query", json={"sql": "SELECT 1"})
        assert _res.status_code == 500
        assert "secret detail" not in _res.text
        assert log.error.called
