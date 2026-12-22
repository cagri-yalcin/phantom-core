"""The shipped thresholds stand on measured ground (EK-19, docs/THRESHOLDS.md).

Several defaults sit at one end of the range that works, and the report says
which. What must not happen is a default that only works at that exact value.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import pytest

from phantom_core.config import apply_overrides
from phantom_core.core.sensitivity import numeric_keys
from tests.quality.harness import load_scenarios, measure_all

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from threshold_report import SETTINGS  # noqa: E402

pytestmark = pytest.mark.quality


def test_every_threshold_is_in_the_report(settings: dict[str, Any]) -> None:
    assert {f"correlation.{name}" for name in SETTINGS} == set(numeric_keys(settings))


@pytest.mark.parametrize("name", list(SETTINGS))
def test_default_is_among_the_best_and_the_setting_is_measured(
    name: str, settings: dict[str, Any], tmp_path: Path
) -> None:
    values, _ = SETTINGS[name]
    current = settings["correlation"][name]
    f1 = {}
    for value in values:
        workspace = tmp_path / str(value)
        workspace.mkdir()
        config = apply_overrides(settings, {f"correlation.{name}": value})
        f1[value] = measure_all(config, workspace, store=False)[0].f1

    at = values.index(current)
    assert f1[current] == max(f1.values()), "another value detects better"
    neighbours = [v for i, v in enumerate(values) if abs(i - at) == 1]
    assert any(f1[v] == f1[current] for v in neighbours), "only this exact value works"
    # A setting no value of which changes anything is a setting nobody tested.
    # That was true of spray_benign_success_ratio until v0.13.0 (AIL-032).
    assert min(f1.values()) < f1[current], "no scenario depends on this setting"


def test_report_shows_the_current_defaults_and_library(settings: dict[str, Any]) -> None:
    text = (ROOT / "docs" / "THRESHOLDS.md").read_text(encoding="utf-8")
    marked = dict(re.findall(r"## `correlation\.(\w+)`.*?\| \*\*([\d.]+)\*\* ←", text, re.S))
    assert marked == {n: f"{settings['correlation'][n]:g}" for n in SETTINGS}
    assert f"{len(load_scenarios())} labelled scenarios" in text
