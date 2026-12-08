import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
FIRST_PARTY = ("prioritizer", "shared", "config", "apps", "main")


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def _first_party(name: str) -> bool:
    return name.split(".")[0] in FIRST_PARTY


def _sources() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_sources_are_discovered() -> None:
    assert any(_module_name(p) == "prioritizer.domain" for p in _sources())


@pytest.mark.parametrize("path", _sources(), ids=_module_name)
def test_domain_imports_only_stdlib_and_itself(path: Path) -> None:
    if not _module_name(path).startswith("prioritizer.domain"):
        return
    offenders = {
        imp
        for imp in _imports(path)
        if not imp.startswith("prioritizer.domain")
        and imp.split(".")[0] not in sys.stdlib_module_names
    }
    assert not offenders, f"{path}: domain must not import {offenders}"


@pytest.mark.parametrize("path", _sources(), ids=_module_name)
def test_application_does_not_import_outer_layers(path: Path) -> None:
    if not _module_name(path).startswith("prioritizer.application"):
        return
    allowed = ("prioritizer.domain", "prioritizer.application", "shared")
    offenders = {imp for imp in _imports(path) if _first_party(imp) and not imp.startswith(allowed)}
    assert not offenders, f"{path}: application must not import {offenders}"


@pytest.mark.parametrize("path", _sources(), ids=_module_name)
def test_apps_do_not_import_domain_directly(path: Path) -> None:
    if not _module_name(path).startswith("apps"):
        return
    offenders = {imp for imp in _imports(path) if imp.startswith("prioritizer.domain")}
    assert not offenders, f"{path}: apps go through the application layer, not {offenders}"


@pytest.mark.parametrize("path", _sources(), ids=_module_name)
def test_only_container_imports_infrastructure(path: Path) -> None:
    module = _module_name(path)
    if module == "config.container" or module.startswith("prioritizer.infrastructure"):
        return
    offenders = {imp for imp in _imports(path) if imp.startswith("prioritizer.infrastructure")}
    assert not offenders, f"{path}: only config.container may import {offenders}"
