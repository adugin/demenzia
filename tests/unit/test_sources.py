"""Catch syntax errors even in platform-specific modules a local run cannot import."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [
    path
    for folder in ("clients", "server", "shared", "scripts", "tests")
    for path in (ROOT / folder).rglob("*.py")
]


def test_python_sources_parse():
    assert SOURCES
    for path in SOURCES:
        ast.parse(path.read_bytes(), filename=str(path), feature_version=(3, 12))


@pytest.mark.parametrize("package", ["clients/ubuntu", "server/ubuntu"])
def test_runtime_modules_can_be_installed_flat(package):
    paths = {p.name for p in (ROOT / package).glob("*.py")}
    shared = {p.name for p in (ROOT / "shared/linux").glob("*.py")}
    assert paths and shared
    assert not paths & shared
