from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1]

# The protocol is meant to be extracted, so it imports nothing but itself
ALLOWED_APP_IMPORTS = ("app.protocol",)

# Layers, bottom up: a subpackage may import its own modules and the ones listed here
LAYERS: dict[str, tuple[str, ...]] = {
    "_common": (),
    "constant": ("_common",),
    "run": ("_common", "constant"),
    "storage": ("_common",),
    "metadata": ("_common", "constant", "run"),
    "asset": ("_common", "constant", "run", "storage", "metadata"),
}

MODULES = sorted(p for p in PACKAGE.rglob("*.py") if "tests" not in p.parts and p.name != "conftest.py")


def _app_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.append(node.module)
        elif isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
    return [m for m in found if m == "app" or m.startswith("app.")]


def _layer(path: Path) -> str | None:
    parts = path.relative_to(PACKAGE).parts
    return parts[0] if len(parts) > 1 else None


class TestProtocolBoundary:
    @pytest.mark.parametrize("path", MODULES, ids=lambda p: str(p.relative_to(PACKAGE)))
    def test_module_imports_only_the_protocol_and_the_domain_base(self, path):
        bad = [m for m in _app_imports(path) if not m.startswith(ALLOWED_APP_IMPORTS)]
        assert bad == []

    def test_modules_were_found(self):
        assert len(MODULES) > 15

    @pytest.mark.parametrize("name", ["resource", "setting", "service", "cline"])
    def test_no_module_mentions_an_application_layer(self, name):
        for path in MODULES:
            assert f"app.{name}" not in path.read_text(encoding="utf-8")


class TestLayers:
    def test_every_subpackage_has_a_layer(self):
        found = {p.name for p in PACKAGE.iterdir() if p.is_dir() and (p / "__init__.py").exists() and p.name != "tests"}
        assert found == set(LAYERS)

    @pytest.mark.parametrize("path", [p for p in MODULES if _layer(p)], ids=lambda p: str(p.relative_to(PACKAGE)))
    def test_a_layer_imports_only_the_layers_below_it(self, path):
        layer = _layer(path)
        allowed = (layer, *LAYERS[layer])
        bad = []
        for module in _app_imports(path):
            parts = module.split(".")
            if parts[:2] == ["app", "protocol"] and len(parts) > 2 and parts[2] in LAYERS and parts[2] not in allowed:
                bad.append(module)
        assert bad == []
