from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from fortress_app.dra import DRALimits, DRAQueryError, DRAQueryTimeoutError, DRARejectedError, DRASession
from fortress_app.dra.guard import DRAGuard
from fortress_app.mount._common import DRAMount


@pytest.fixture
def data_dir(
    tmp_path: Path,
) -> str:
    _inside: Path = tmp_path / "inside"
    _inside.mkdir()
    duckdb.execute(f"COPY (SELECT range AS v FROM range(5)) TO '{_inside}/a.parquet'")
    (tmp_path / "secret.csv").write_text("key\nsk-live\n")
    return f"{_inside}/"


@pytest.fixture
def session(
    data_dir: str,
):
    _session: DRASession = DRASession(
        directories=[data_dir],
        limits=DRALimits(max_rows=3),
    )
    yield _session
    _session.close()


class TestDRASandbox:
    @pytest.mark.parametrize(
        "sql",
        [
            "",
            "SELECT 1; SELECT 2",
            "SET enable_external_access = true",
            "ATTACH ':memory:' AS other",
            "COPY (SELECT 1) TO 'x.csv'",
            "INSTALL httpfs",
            "CREATE TABLE t (a INT)",
        ],
    )
    def test_only_one_select_is_accepted(
        self,
        session: DRASession,
        sql: str,
    ):
        with pytest.raises(DRARejectedError):
            session.query(sql)

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT * FROM read_csv('{root}/secret.csv')",
            "SELECT * FROM '{root}/secret.csv'",
            "SELECT * FROM read_text('{root}/inside/../secret.csv')",
            "SELECT * FROM read_csv('https://example.com/a.csv')",
        ],
    )
    def test_files_outside_the_directories_are_not_read(
        self,
        session: DRASession,
        tmp_path: Path,
        sql: str,
    ):
        with pytest.raises(DRAQueryError):
            session.query(sql.format(root=tmp_path))

    def test_mount_becomes_a_view_and_rows_are_capped(
        self,
        session: DRASession,
        data_dir: str,
    ):
        _mount: DRAMount = DRAMount(
            name="demo.numbers",
            directory=data_dir,
            files=(f"{data_dir}a.parquet",),
        )
        _result = session.query("SELECT v FROM demo.numbers ORDER BY v", [_mount])
        assert _result.rows == [[0], [1], [2]]
        assert _result.truncated_by == "rows"

    def test_long_query_is_interrupted(
        self,
        data_dir: str,
    ):
        _session: DRASession = DRASession(
            directories=[data_dir],
            limits=DRALimits(timeout_seconds=0.2),
        )
        try:
            with pytest.raises(DRAQueryTimeoutError):
                _session.query("SELECT count(*) FROM range(100000000000) a WHERE hash(a.range) = 1")
        finally:
            _session.close()

    @pytest.mark.parametrize(
        "name,directory,files",
        [
            ("main.numbers", "/data/", ()),
            ("demo.bad-name", "/data/", ()),
            ("demo.numbers", "relative/", ()),
            ("demo.numbers", "/data/", ("/data/../etc/passwd",)),
            ("demo.numbers", "/data/", ("/data/*.parquet",)),
        ],
    )
    def test_unsafe_mounts_are_refused(
        self,
        name: str,
        directory: str,
        files: tuple,
    ):
        with pytest.raises(DRARejectedError):
            DRAGuard.check_mount(DRAMount(name=name, directory=directory, files=files))
