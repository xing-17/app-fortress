from __future__ import annotations

from pathlib import Path

import pytest

from fortress_app.setting import NodeSetting


def _write(
    tmp_path: Path,
    extra: str = "",
) -> Path:
    _path: Path = tmp_path / "node.yaml"
    _path.write_text(
        "name: n\n"
        "secret: ${FORTRESS_TEST_SECRET}\n"
        f"{extra}"
        "vaults:\n  - {name: v, kind: fortress, filesystem: local, bucket: ./vault}\n"
    )
    (tmp_path / ".env").write_text(f"FORTRESS_TEST_SECRET={'x' * 32}\n")
    return _path


class TestNodeSetting:
    def test_secrets_come_from_the_env_file(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.delenv("FORTRESS_TEST_SECRET", raising=False)
        _setting: NodeSetting = NodeSetting.load(_write(tmp_path))
        assert _setting.secret.get_secret_value() == "x" * 32

    def test_a_public_address_needs_tls(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.delenv("FORTRESS_TEST_SECRET", raising=False)
        with pytest.raises(ValueError, match="tls"):
            NodeSetting.load(_write(tmp_path, "host: 0.0.0.0\n"))
