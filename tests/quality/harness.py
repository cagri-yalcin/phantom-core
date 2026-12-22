"""Detection-quality measurement (EK-4).

Passing tests say the code runs. This says how well it detects, which for a
detection platform is the question that matters. Each labelled scenario declares
the findings a correct detector should produce; the harness runs the real
pipeline and scores the output as precision, recall and F1.

A produced finding matches a label when the rule matches and every key the label
names (actor, asset) matches the finding's own details. Labels therefore pin the
*subject* of a detection, not its exact evidence list, so refactoring how a burst
is bounded does not break the measurement while a missed detection does.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import Finding
from phantom_core.ingest.collector import DataCollector
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository

SCENARIO_DIR = Path(__file__).resolve().parents[1] / "scenarios"


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    description: str
    events: tuple[Mapping[str, Any], ...]
    expected: tuple[Mapping[str, str], ...]


@dataclass(frozen=True, slots=True)
class Measurement:
    """Confusion counts and the derived metrics."""

    true_positives: int
    false_positives: int
    false_negatives: int

    @property
    def precision(self) -> float:
        produced = self.true_positives + self.false_positives
        return self.true_positives / produced if produced else 1.0

    @property
    def recall(self) -> float:
        expected = self.true_positives + self.false_negatives
        return self.true_positives / expected if expected else 1.0

    @property
    def f1(self) -> float:
        precision, recall = self.precision, self.recall
        if precision + recall == 0:
            return 0.0
        return 2 * precision * recall / (precision + recall)

    def __add__(self, other: Measurement) -> Measurement:
        return Measurement(
            self.true_positives + other.true_positives,
            self.false_positives + other.false_positives,
            self.false_negatives + other.false_negatives,
        )


def load_scenarios(directory: Path = SCENARIO_DIR) -> tuple[Scenario, ...]:
    scenarios: list[Scenario] = []
    for path in sorted(directory.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        scenarios.append(
            Scenario(
                name=str(payload["name"]),
                description=str(payload.get("description", "")),
                events=tuple(payload["events"]),
                expected=tuple(payload.get("expected", ())),
            )
        )
    if not scenarios:
        raise FileNotFoundError(
            f"no scenarios in {directory}; run scripts/generate_scenarios.py"
        )
    return tuple(scenarios)


def _matches(finding: Finding, label: Mapping[str, str]) -> bool:
    if finding.rule_id != label.get("rule_id"):
        return False
    for key in ("actor", "asset_id"):
        if key in label and str(finding.details.get(key, "")) != label[key]:
            return False
    return True


def measure_scenario(
    scenario: Scenario, settings: Mapping[str, Any], workspace: Path, *, store: bool = True
) -> tuple[Measurement, tuple[Finding, ...]]:
    """Run one scenario through the real pipeline and score the output.

    ``store=False`` skips the database, which matters when the same library is
    measured dozens of times: file writes made that take 12 minutes on Windows.
    """
    events_path = workspace / f"{scenario.name}.json"
    events_path.write_text(json.dumps(list(scenario.events)), encoding="utf-8")

    repository = SqliteAnalysisRepository(workspace / f"{scenario.name}.db")
    engine, source = AnalysisEngine(repository), source_for("json", events_path)
    if store:
        repository.initialise()
        result = engine.run(source, settings)
    else:
        result = engine.evaluate(DataCollector().collect(source), settings)

    unmatched = list(result.findings)
    matched_labels = 0
    for label in scenario.expected:
        for index, finding in enumerate(unmatched):
            if _matches(finding, label):
                unmatched.pop(index)
                matched_labels += 1
                break

    measurement = Measurement(
        true_positives=matched_labels,
        false_positives=len(unmatched),
        false_negatives=len(scenario.expected) - matched_labels,
    )
    return measurement, tuple(result.findings)


def measure_all(
    settings: Mapping[str, Any],
    workspace: Path,
    scenarios: Iterable[Scenario] | None = None,
    *,
    store: bool = True,
) -> tuple[Measurement, dict[str, Measurement]]:
    per_scenario: dict[str, Measurement] = {}
    total = Measurement(0, 0, 0)
    for scenario in scenarios if scenarios is not None else load_scenarios():
        measurement, _ = measure_scenario(scenario, settings, workspace, store=store)
        per_scenario[scenario.name] = measurement
        total = total + measurement
    return total, per_scenario


def format_report(total: Measurement, per_scenario: Mapping[str, Measurement]) -> str:
    """Human-readable table, reused verbatim in TEST_REPORT.md."""
    lines = [
        f"{'scenario':28} {'TP':>3} {'FP':>3} {'FN':>3} {'precision':>10} "
        f"{'recall':>8} {'f1':>6}",
        "-" * 68,
    ]
    for name in sorted(per_scenario):
        m = per_scenario[name]
        lines.append(
            f"{name:28} {m.true_positives:3d} {m.false_positives:3d} "
            f"{m.false_negatives:3d} {m.precision:10.3f} {m.recall:8.3f} {m.f1:6.3f}"
        )
    lines.append("-" * 68)
    lines.append(
        f"{'TOTAL':28} {total.true_positives:3d} {total.false_positives:3d} "
        f"{total.false_negatives:3d} {total.precision:10.3f} {total.recall:8.3f} "
        f"{total.f1:6.3f}"
    )
    return "\n".join(lines)


def rule_coverage(scenarios: Sequence[Scenario]) -> set[str]:
    return {str(label["rule_id"]) for s in scenarios for label in s.expected}
