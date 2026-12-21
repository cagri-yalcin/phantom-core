"""Enforces a detection-quality floor in CI (NFR-7).

If a refactor silently stops detecting password spraying, the unit tests still
pass and this one fails. That is the point.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.quality.harness import format_report, load_scenarios, measure_all, measure_scenario

pytestmark = pytest.mark.quality

MINIMUM_F1 = 0.85
MINIMUM_PRECISION = 0.80
MINIMUM_RECALL = 0.80


def test_scenario_library_covers_every_shipped_rule() -> None:
    """A rule with no labelled scenario is a rule whose quality is unmeasured."""
    from phantom_core.correlate.graph import (
        RULE_COMPROMISE_CHAIN,
        RULE_LATERAL_MOVEMENT,
        RULE_PASSWORD_SPRAYING,
    )
    from phantom_core.plugins.builtin.failed_login_threshold import RULE_ID as RULE_FAILED_LOGIN
    from phantom_core.plugins.builtin.post_access_activity import RULE_ID as RULE_POST_ACCESS
    from tests.quality.harness import rule_coverage

    shipped = {
        RULE_FAILED_LOGIN,
        RULE_POST_ACCESS,
        RULE_LATERAL_MOVEMENT,
        RULE_PASSWORD_SPRAYING,
        RULE_COMPROMISE_CHAIN,
    }
    assert shipped <= rule_coverage(load_scenarios())


def test_benign_scenarios_stay_silent(settings: dict[str, Any], tmp_path: Path) -> None:
    """False positives are the fastest way to make a detection platform ignored."""
    for scenario in load_scenarios():
        if scenario.expected:
            continue
        measurement, findings = measure_scenario(scenario, settings, tmp_path)
        assert measurement.false_positives == 0, (
            f"{scenario.name} produced {[f.rule_id for f in findings]}"
        )


def test_attack_scenarios_are_detected(settings: dict[str, Any], tmp_path: Path) -> None:
    for scenario in load_scenarios():
        if not scenario.expected:
            continue
        measurement, findings = measure_scenario(scenario, settings, tmp_path)
        assert measurement.false_negatives == 0, (
            f"{scenario.name} missed a detection; produced {[f.rule_id for f in findings]}"
        )


def test_overall_quality_meets_the_configured_floor(
    settings: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    total, per_scenario = measure_all(settings, tmp_path)
    with capsys.disabled():
        print("\n" + format_report(total, per_scenario))
    assert total.precision >= MINIMUM_PRECISION
    assert total.recall >= MINIMUM_RECALL
    assert total.f1 >= MINIMUM_F1
