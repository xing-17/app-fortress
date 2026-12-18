from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Packages of the server, the library must not import them
SERVER_PACKAGES = ("app.service", "app.cline")

# Dependencies that only the node extra brings
BLOCKED = ("duckdb", "pyarrow", "mcp", "starlette", "uvicorn")

_SCRIPT = """
import importlib
import pkgutil
import sys

BLOCKED = {blocked!r}
SERVER = {server!r}


class _Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"blocked: {{name}}", name=name)
        return None


sys.meta_path.insert(0, _Block())

import app

_failed = []
_count = 0
for _info in pkgutil.walk_packages(app.__path__, "app."):
    _name = _info.name
    if ".tests" in _name or _name.startswith(SERVER):
        continue
    try:
        importlib.import_module(_name)
        _count += 1
    except Exception as e:
        _failed.append(f"{{_name}}: {{e!r}}")

print(_count)
if _failed:
    print("\\n".join(_failed))
    sys.exit(1)
"""


def _run(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )


class TestLibraryBoundary:
    def test_every_library_module_imports_without_server_dependencies(self):
        result = _run(_SCRIPT.format(blocked=BLOCKED, server=SERVER_PACKAGES))
        assert result.returncode == 0, result.stdout + result.stderr

    @pytest.mark.parametrize("name", BLOCKED)
    def test_blocker_hides_server_dependency(self, name):
        script = f"""
import sys
class _Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == {name!r}:
            raise ModuleNotFoundError(name, name=name)
        return None
sys.meta_path.insert(0, _Block())
try:
    import {name}
except ModuleNotFoundError:
    sys.exit(0)
sys.exit(1)
"""
        assert _run(script).returncode == 0
