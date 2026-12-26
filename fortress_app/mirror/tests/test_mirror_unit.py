from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from fortress_app.conftest import VaultKit
from fortress_app.errors import NodeNotFoundError
from fortress_app.mount._common import MountFactory
from fortress_app.service.service import NodeService
from fortress_app.service.stack import Listener, NodeStack
from fortress_app.setting import FortressSetting, MirrorSetting, NodeSetting


def _setting(
    tmp_path: Path,
    vault_root: Path,
    others: tuple[dict, ...] = (),
    **vault,
) -> NodeSetting:
    _vault: dict = {
        "name": "copy",
        "kind": "mirror",
        "filesystem": "local",
        "bucket": str(tmp_path / "mirror"),
        "upstream": {"filesystem": "local", "bucket": str(vault_root)},
        "every_hours": 24,
        **vault,
    }
    return NodeSetting.model_validate(
        {
            "name": "main",
            "secret": "s" * 32,
            "work_dir": tmp_path / "work",
            "vaults": [*others, _vault],
            "hub": {"web": {"port": 8802}},
        }
    )


@pytest.fixture
def stack(
    tmp_path: Path,
    vault_root: Path,
    kit: VaultKit,
):
    kit.write()
    kit.fortress.write_manifest("demo")
    _stack: NodeStack = NodeStack(_setting(tmp_path, vault_root))
    yield _stack
    _stack.fleet.stop()
    _stack.service.stop()


def _client(
    stack: NodeStack,
) -> TestClient:
    _listener: Listener = next(_l for _l in stack.listeners() if _l.name == "web")
    return TestClient(_listener.app, base_url="http://127.0.0.1:8802", client=("127.0.0.1", 5000))


class TestNodePage:
    def test_the_selected_vault_is_the_one_shown(
        self,
        tmp_path: Path,
        vault_root: Path,
        kit: VaultKit,
    ):
        kit.write()
        kit.fortress.write_manifest("demo")
        _own: dict = {"name": "v", "kind": "fortress", "filesystem": "local", "bucket": str(vault_root)}
        _stack: NodeStack = NodeStack(_setting(tmp_path, vault_root, others=(_own,)))
        try:
            _web: TestClient = _client(_stack)
            _first: str = _web.get("/nodes/main").text
            assert 'class="vault on" href="/nodes/main?vault=v&amp;' in _first
            assert 'data-vault="copy"' not in _first
            assert 'class="vault on" href="/nodes/main?vault=v&amp;' in _web.get("/nodes/main?vault=nope").text

            _copy: str = _web.get("/nodes/main?vault=copy&hours=1").text
            assert 'class="vault on" href="/nodes/main?vault=copy&amp;' in _copy
            assert 'data-vault="copy"' in _copy and "No sources yet" in _copy
            assert "&amp;vault=copy" in _copy
            assert 'href="/nodes/main?vault=copy"' in _web.get("/nodes").text

            _stack.service.mirrors.sync("copy")
            _stack.service.mirrors.wait("copy", 30)
            _stack.fleet.refresh("main")
            assert "q=copy.demo.%2A" in _web.get("/nodes/main?vault=copy").text
            _data: str = _web.get("/data?q=copy.demo.*").text
            assert ">mirror</span>" in _data
            assert ">mirror</span>" not in _web.get("/data?q=v.demo.*").text
        finally:
            _stack.fleet.stop()
            _stack.service.stop()


class TestMirrorBoard:
    def test_sync_from_the_web_makes_the_data_readable(
        self,
        stack: NodeStack,
    ):
        _web: TestClient = _client(stack)
        assert stack.service.catalog.sources() == []
        assert "never synced" in _web.get("/nodes/main").text

        _response = _web.post("/api/mirrors/copy")
        assert _response.status_code == 202, _response.text
        stack.service.mirrors.wait("copy", 30)

        (_mirror,) = stack.service.mirrors.list()
        assert (_mirror["status"], _mirror["tier"], _mirror["errors"]) == ("succeeded", "compact", [])
        assert _mirror["copied"] > 0
        assert [_s["name"] for _s in stack.service.catalog.sources()] == ["demo"]
        assert "succeeded" in _web.get("/nodes/main").text

    def test_bad_requests_are_refused(
        self,
        stack: NodeStack,
    ):
        _web: TestClient = _client(stack)
        assert _web.post("/api/mirrors/nope").status_code == 404
        _foreign = _web.post("/api/mirrors/copy", headers={"origin": "https://evil.example"})
        assert _foreign.status_code == 403
        with pytest.raises(NodeNotFoundError):
            stack.service.mirrors.sync("nope")

    def test_interval_syncs_include_the_first_one(
        self,
        stack: NodeStack,
    ):
        _mirrors = stack.service.mirrors
        _mirrors.sync_due()
        _mirrors.wait("copy", 30)
        assert _mirrors.list()[0]["status"] == "succeeded"
        _first: str = _mirrors.list()[0]["started_at"]
        _mirrors.sync_due()
        assert _mirrors.list()[0]["started_at"] == _first

        _mirrors.sync_due(datetime.now(timezone.utc) + timedelta(hours=25))
        _mirrors.wait("copy", 30)
        assert _mirrors.list()[0]["started_at"] != _first

    def test_a_mirror_without_interval_is_synced_by_hand_only(
        self,
        tmp_path: Path,
        vault_root: Path,
        kit: VaultKit,
    ):
        kit.write()
        _service: NodeService = NodeService(_setting(tmp_path, vault_root, every_hours=None))
        _service.mirrors.sync_due()
        assert _service.mirrors.list()[0]["status"] == "never synced"
        _service.stop()

    def test_a_failed_first_sync_is_tried_again_sooner(
        self,
        tmp_path: Path,
        vault_root: Path,
    ):
        _upstream: dict = {"filesystem": "local", "bucket": str(tmp_path / "mirror")}
        _service: NodeService = NodeService(_setting(tmp_path, vault_root, upstream=_upstream))
        _mirrors = _service.mirrors
        _mirrors.sync_due()
        _mirrors.wait("copy", 30)
        assert _mirrors.list()[0]["status"] == "failed"
        _first: str = _mirrors.list()[0]["started_at"]

        _mirrors.sync_due(datetime.now(timezone.utc) + timedelta(minutes=4))
        assert _mirrors.list()[0]["started_at"] == _first
        _mirrors.sync_due(datetime.now(timezone.utc) + timedelta(minutes=6))
        _mirrors.wait("copy", 30)
        assert _mirrors.list()[0]["started_at"] != _first
        assert _mirrors.list()[0]["failures"] == 2
        _service.stop()

    @pytest.mark.parametrize(
        "change",
        [{"tier": "all"}, {"upstream": {"filesystem": "local", "bucket": "elsewhere"}}],
    )
    def test_a_setting_that_contradicts_the_copy_is_refused(
        self,
        stack: NodeStack,
        tmp_path: Path,
        vault_root: Path,
        change: dict,
    ):
        stack.service.mirrors.sync("copy")
        stack.service.mirrors.wait("copy", 30)
        with pytest.raises(ValueError, match="holds a 'compact' mirror"):
            NodeService(_setting(tmp_path, vault_root, **change))

    def test_a_mirror_declared_as_fortress_is_refused(
        self,
        stack: NodeStack,
        tmp_path: Path,
    ):
        stack.service.mirrors.sync("copy")
        stack.service.mirrors.wait("copy", 30)
        _plain: dict = {"name": "copy", "kind": "fortress", "filesystem": "local", "bucket": str(tmp_path / "mirror")}
        with pytest.raises(ValueError, match="kind: mirror"):
            NodeService(
                NodeSetting.model_validate(
                    {"name": "main", "secret": "s" * 32, "vaults": [_plain], "work_dir": tmp_path / "work"}
                )
            )

    def test_data_of_its_own_is_not_taken_over(
        self,
        tmp_path: Path,
        vault_root: Path,
        kit: VaultKit,
    ):
        kit.write()
        _upstream: dict = {"filesystem": "local", "bucket": str(tmp_path / "other")}
        with pytest.raises(ValueError, match="of its own"):
            NodeService(_setting(tmp_path, vault_root, bucket=str(vault_root), upstream=_upstream))

    def test_vault_kinds_and_identity(self):
        _upstream: dict = {
            "filesystem": "oss",
            "bucket": "b",
            "region": "cn-shanghai",
            "identity": {"access_key_id": "id", "access_key_secret": "key", "role_arn": "acs:ram::1:role/r"},
        }
        _node: NodeSetting = NodeSetting.model_validate(
            {
                "name": "main",
                "secret": "s" * 32,
                "vaults": [
                    {"name": "a", "kind": "fortress", "filesystem": "local", "bucket": "a"},
                    {"name": "b", "kind": "mirror", "filesystem": "local", "bucket": "b", "upstream": _upstream},
                ],
            }
        )
        _plain, _mirror = _node.vaults
        assert isinstance(_plain, FortressSetting)
        assert isinstance(_mirror, MirrorSetting)
        assert (_mirror.tier, _mirror.every_hours) == ("compact", None)
        _identity = MountFactory.load(_mirror.upstream).identity()
        assert (_identity.type, _identity.role_arn) == ("ak", "acs:ram::1:role/r")

    @pytest.mark.parametrize("other", ["a", "a/inner", "./a/"])
    def test_vaults_need_folders_of_their_own(
        self,
        other: str,
    ):
        _vaults: list = [
            {"name": _name, "kind": "fortress", "filesystem": "local", "bucket": _bucket}
            for _name, _bucket in (("one", "a"), ("two", other))
        ]
        with pytest.raises(ValueError, match="share a folder"):
            NodeSetting.model_validate({"name": "main", "secret": "s" * 32, "vaults": _vaults})

    def test_a_schedule_names_its_vault_when_there_are_several(self):
        _node: dict = {
            "name": "main",
            "secret": "s" * 32,
            "vaults": [
                {"name": _name, "kind": "fortress", "filesystem": "local", "bucket": _name} for _name in ("one", "two")
            ],
        }
        _schedule: dict = {"name": "daily", "function": "fn", "cron": "@every 1h", "source": "demo"}
        _tasks: dict = {"provider": "aws", "region": "r", "schedules": [_schedule]}
        with pytest.raises(ValueError, match="needs `vault`"):
            NodeSetting.model_validate({**_node, "tasks": _tasks})
        _schedule["vault"] = "two"
        assert NodeSetting.model_validate({**_node, "tasks": _tasks}).tasks.schedules[0].vault == "two"

    @pytest.mark.parametrize(
        "vault",
        [
            {"kind": "mirror"},
            {"upstream": {"filesystem": "local", "bucket": "u"}},
            {"kind": "copy"},
            {"kind": None},
            {"name": "my-vault"},
            {"name": "main"},
            {"name": "all"},
            {"identity": {}},
            {"filesystem": "oss", "region": "r", "identity": {"access_key_id": "id"}},
            {"filesystem": "oss", "region": "r", "identity": {"external_id": "e"}},
        ],
    )
    def test_a_wrong_vault_is_refused(
        self,
        vault: dict,
    ):
        _vault: dict = {"name": "a", "kind": "fortress", "filesystem": "local", "bucket": "a", **vault}
        with pytest.raises(ValueError):
            NodeSetting.model_validate({"name": "main", "secret": "s" * 32, "vaults": [_vault]})
