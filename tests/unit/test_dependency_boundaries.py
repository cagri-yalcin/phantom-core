"""Turns ADR-1 from a claim into a check.

Hexagonal architecture was chosen because two acceptance criteria (US-06,
FR-5.2) are statements about dependency direction. A convention would be broken
by one import line; these tests fail instead.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from phantom_core.plugins.manager import discover_plugins

pytestmark = pytest.mark.unit

SOURCE_ROOT = pathlib.Path(__file__).resolve().parents[2] / "src" / "phantom_core"

#: Modules that touch the outside world. ``ingest`` is split deliberately:
#: ``ingest.readers`` opens files and is an adapter, while ``ingest.collector``
#: only validates and normalises records and is domain logic. The boundary runs
#: between them, not around the package.
ADAPTER_MODULES = (
    "phantom_core.persist",
    "phantom_core.api",
    "phantom_core.report",
    "phantom_core.ingest.readers",
    "phantom_core.ingest.syslog_auth",
    "phantom_core.explain",
)


def _imports_of(package: str) -> set[str]:
    """Every ``phantom_core.*`` module imported anywhere under ``package``."""
    found: set[str] = set()
    root = SOURCE_ROOT / package
    paths = [root] if root.is_dir() else [SOURCE_ROOT / f"{package}.py"]
    for path in paths:
        files = path.rglob("*.py") if path.is_dir() else [path]
        for file in files:
            tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.startswith("phantom_core"):
                        found.add(node.module)
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith("phantom_core"):
                            found.add(alias.name)
    return found


def test_domain_depends_on_nothing_inside_the_package() -> None:
    assert _imports_of("domain") <= {"phantom_core.domain.models"}


def test_ports_depend_only_on_domain() -> None:
    for module in _imports_of("ports"):
        assert module.startswith("phantom_core.domain"), module


@pytest.mark.parametrize("adapter", ADAPTER_MODULES)
def test_core_does_not_import_any_adapter(adapter: str) -> None:
    """The engine orchestrates through ports; it must not reach for an adapter.

    In particular it must not import a reader: the engine is handed an
    ``EventSource``, so adding a third input format cannot touch it.
    """
    for module in _imports_of("core"):
        assert not module.startswith(adapter), f"core imports adapter module {module}"


@pytest.mark.parametrize("pure_package", ["correlate", "risk"])
@pytest.mark.parametrize("adapter", ADAPTER_MODULES)
def test_detection_logic_stays_free_of_infrastructure(pure_package: str, adapter: str) -> None:
    for module in _imports_of(pure_package):
        assert not module.startswith(adapter), f"{pure_package} imports {module}"


def test_the_collector_itself_imports_no_reader() -> None:
    """Validation must not know which medium a record arrived from."""
    collector = SOURCE_ROOT / "ingest" / "collector.py"
    tree = ast.parse(collector.read_text(encoding="utf-8"), filename=str(collector))
    modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert "phantom_core.ingest.readers" not in modules


def test_every_plugin_imports_only_domain_and_ports() -> None:
    """US-06: a rule must be addable without the core, and without infrastructure."""
    allowed = (
        "phantom_core.domain",
        "phantom_core.ports",
        "phantom_core.plugins.base",
        # A package re-exporting its own submodules is not an outward dependency.
        "phantom_core.plugins.builtin",
    )
    for module in _imports_of("plugins/builtin"):
        assert module.startswith(allowed), f"plugin imports {module}"


def test_plugins_are_discovered_without_the_core_listing_them() -> None:
    """Discovery is by scan and entry point, not by a hand-maintained registry."""
    discovered = discover_plugins()
    assert {"failed_login_threshold", "post_access_activity"} <= set(discovered)
    core_imports = _imports_of("core")
    assert not any("plugins.builtin" in module for module in core_imports)
