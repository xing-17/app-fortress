from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from fortress_region.protocol import AssetLayout, Tier

from fortress_app.catalog import NodeCatalog
from fortress_app.conftest import VaultKit
from fortress_app.errors import NodeBadRequestError, NodeNotFoundError
from fortress_app.setting import VaultSetting


@pytest.fixture
def catalog(
    vault_root: Path,
    kit: VaultKit,
) -> NodeCatalog:
    kit.write()
    return NodeCatalog(
        [
            VaultSetting(
                name="v",
                filesystem="local",
                bucket=str(vault_root),
            )
        ],
        cache_seconds=0,
    )


class TestNodeCatalog:
    def test_lists_and_describes_a_dataset(
        self,
        catalog: NodeCatalog,
    ):
        (_source,) = catalog.sources()
        assert (_source["name"], _source["vault"], _source["dataset_count"], _source["failed"]) == ("demo", "v", 1, [])
        assert catalog.dataset_names("demo") == ["sample_daily"]

        _detail: dict[str, Any] = catalog.dataset("demo", "sample_daily")
        assert _detail["queryable"] is True
        assert [_c["name"] for _c in _detail["columns"]] == ["date", "v"]
        assert _detail["quality"]["rows"] == 2
        assert _detail["quality"]["null_rates"]["v"] == 0

    def test_a_failed_run_is_reported(
        self,
        catalog: NodeCatalog,
        kit: VaultKit,
    ):
        with pytest.raises(RuntimeError):
            kit.dataset().run(params={"fail": True})

        assert catalog.sources()[0]["failed"] == ["sample_daily"]
        (_failed,) = catalog.runs("demo", "sample_daily", status="failed")
        assert catalog.runs("demo", "sample_daily", limit=1) == [_failed]

        _detail: dict[str, Any] = catalog.run("demo", "sample_daily", _failed["run_id"])
        assert _detail["status"] == "failed"
        assert _detail["files"] == []

    def test_mounts_only_the_datasets_a_statement_names(
        self,
        catalog: NodeCatalog,
    ):
        (_mount,) = catalog.mounts("SELECT * FROM demo.sample_daily")
        assert _mount.name == "demo.sample_daily"
        assert [_mount.directory] == catalog.directories()
        assert _mount.files
        assert catalog.mounts("select 1") == []

    def test_building_the_manifest_is_logged_once_until_it_changes(
        self,
        catalog: NodeCatalog,
        vault_root: Path,
        caplog: pytest.LogCaptureFixture,
    ):
        caplog.set_level(logging.INFO, logger="fortress.catalog")
        # The fixture writes no manifest
        catalog.sources()
        catalog.sources()
        (_record,) = caplog.records
        assert (_record.levelname, _record.metadata["datasets"], _record.metadata["errors"]) == ("INFO", 1, {})

        _layout: AssetLayout = AssetLayout(source="demo", dataset="sample_daily", tier=Tier.COMPACT)
        (vault_root / _layout.snapshot_location()).write_text("broken")
        catalog.sources()
        _record = caplog.records[-1]
        assert (_record.levelname, list(_record.metadata["errors"])) == ("WARNING", ["sample_daily"])

    def test_rejects_unknown_names_and_bad_arguments(
        self,
        catalog: NodeCatalog,
    ):
        with pytest.raises(NodeNotFoundError):
            catalog.datasets("nope")
        with pytest.raises(NodeNotFoundError):
            catalog.dataset("demo", "nope")
        with pytest.raises(NodeNotFoundError):
            catalog.run("demo", "sample_daily", "../..")
        with pytest.raises(NodeBadRequestError):
            catalog.runs("demo", "sample_daily", status="nope")
        with pytest.raises(NodeBadRequestError):
            catalog.runs("demo", "sample_daily", limit=0)
