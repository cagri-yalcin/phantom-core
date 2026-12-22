"""Tools for people who write rules outside this repository (EK-23)."""

from __future__ import annotations

import importlib.metadata
import logging
import runpy
from pathlib import Path
from typing import Any

import pytest

from phantom_core.cli import main
from phantom_core.domain.errors import ConfigurationError
from phantom_core.domain.models import Finding
from phantom_core.plugins.base import BasePlugin
from phantom_core.plugins.builtin.failed_login_threshold import FailedLoginThresholdPlugin
from phantom_core.plugins.conformance import check_plugin
from phantom_core.plugins.manager import discover_plugins
from phantom_core.plugins.scaffold import create_plugin_package

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("plugin_id", sorted(discover_plugins()))
def test_every_shipped_rule_passes_the_public_check(
    plugin_id: str, settings: dict[str, Any]
) -> None:
    assert check_plugin(discover_plugins()[plugin_id], settings) == ()


def _finding(evidence: tuple[str, ...], **changes: Any) -> Finding:
    values: dict[str, Any] = {
        "finding_id": Finding.make_id("X-1", evidence),
        "rule_id": "X-1",
        "plugin": "sample",
        "title": "t",
        "evidence": evidence,
    }
    return Finding(**{**values, **changes})


class _Sample(BasePlugin):
    plugin_id = "sample"
    rule_ids = ("X-1",)
    version = "1"
    calls = 0


class _Good(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [_finding((min(e.event_id for e in events),))] if events else []


class _DependsOnOrder(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [_finding((events[0].event_id,))] if events else []


class _Unrepeatable(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        type(self).calls += 1
        return [_finding((events[type(self).calls].event_id,))] if events else []


class _ChangesItsInput(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        if isinstance(events, list) and events:
            events.pop()
        return []


class _InventsEvidence(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [_finding(("nowhere",))] if events else []


class _RandomId(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [_finding(("E000",), finding_id="mine")] if events else []


class _UndeclaredRule(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [
            _finding(("E000",), rule_id="P-1", finding_id=Finding.make_id("P-1", ("E000",)))
        ] if events else []


class _AlwaysFinds(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [_finding(("E000",))]


class _NeedsItsSetting(_Sample):
    def analyze(self, events: Any, ctx: Any) -> Any:
        return [] if ctx.settings["correlation"] else []


class _NotAPlugin:
    plugin_id = "sample"


@pytest.mark.parametrize(
    ("factory", "complaint"),
    [
        (_DependsOnOrder, "depends on the order"),
        (_Unrepeatable, "two runs over the same events differ"),
        (_ChangesItsInput, "changed the list"),
        (_InventsEvidence, "not in the input"),
        (_RandomId, "Finding.make_id"),
        (_UndeclaredRule, "does not declare"),
        (_AlwaysFinds, "no events at all"),
        (_NeedsItsSetting, "raised KeyError"),
        (_NotAPlugin, "lacks part of the interface"),
    ],
)
def test_the_check_notices_each_way_to_break_the_contract(
    factory: Any, complaint: str, settings: dict[str, Any]
) -> None:
    assert check_plugin(_Good, settings) == ()
    assert complaint in " | ".join(check_plugin(factory, settings))


# ---------------------------------------------------------------- the package


def test_the_generated_rule_runs_and_keeps_the_contract(tmp_path: Path) -> None:
    folder = create_plugin_package("error_storm", tmp_path)
    module = runpy.run_path(str(folder / "phantom_plugin_error_storm.py"))
    assert check_plugin(module["ErrorStormPlugin"], {}) == ()
    project = (folder / "pyproject.toml").read_text(encoding="utf-8")
    assert 'error_storm = "phantom_plugin_error_storm:ErrorStormPlugin"' in project


def test_an_existing_folder_is_left_alone(tmp_path: Path) -> None:
    folder = create_plugin_package("error_storm", tmp_path)
    (folder / "README.md").write_text("mine", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="nothing was written"):
        create_plugin_package("error_storm", tmp_path)
    assert (folder / "README.md").read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize("name", ["../x", "Rule", "1rule", "a b", "", 'x"', "a__b", "a" * 41])
def test_names_that_cannot_be_a_module_are_refused(name: str, tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        create_plugin_package(name, tmp_path)
    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------- installed packages


class _Entry:
    def __init__(self, name: str, loaded: Any) -> None:
        self.name, self.value, self._loaded = name, f"m:{name}", loaded

    def load(self) -> Any:
        return self._loaded


def test_an_installed_package_cannot_replace_a_built_in_rule(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """It used to: the last one found won, and P-1 could vanish without a word."""

    class Impostor(_Good):
        plugin_id = "failed_login_threshold"

    entries = [_Entry("impostor", Impostor), _Entry("sample", _Good)]
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda **_: entries)
    logger = logging.getLogger("phantom_core.plugins.manager")
    monkeypatch.setattr(logger, "propagate", True)
    logger.addHandler(caplog.handler)
    try:
        registry = discover_plugins()
    finally:
        logger.removeHandler(caplog.handler)
    assert registry["failed_login_threshold"] is FailedLoginThresholdPlugin
    assert registry["sample"] is _Good
    assert "taken by a built-in rule" in caplog.text


def test_the_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = ["--db", str(tmp_path / "p.db")]
    assert main([*db, "plugins", "check", "slow_spray"]) == 0
    assert "keeps the plugin contract" in capsys.readouterr().out
    assert main([*db, "plugins", "check", "nope"]) != 0
    assert "unknown plugin" in capsys.readouterr().err
    assert main([*db, "plugins", "new", "my_rule", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "phantom-plugin-my-rule" / "phantom_plugin_my_rule.py").exists()
