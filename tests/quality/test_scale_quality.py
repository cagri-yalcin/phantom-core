"""Detection quality on realistic background traffic.

The labelled scenario library has no ordinary users in it, so it could not see
the failure this guards against: at 100k events of normal office traffic the
first lateral-movement rule raised 598 false alarms and the incident graph
collapsed into a single 91,415-event incident. Both passed every other test.

This runs the benchmark generator at a size CI can afford and pins the outcome.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.hints import hints_for

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from generate_benchmark_data import generate  # noqa: E402

pytestmark = pytest.mark.quality

EVENTS = 30_000
SEED = 7
MAX_FALSE_ALARMS = 3
MAX_INCIDENT_EVENTS = 500


@pytest.fixture(scope="module")
def outcome(tmp_path_factory: pytest.TempPathFactory) -> Any:
    import yaml

    workdir = tmp_path_factory.mktemp("scale")
    events, _ = generate(EVENTS, SEED)
    path = workdir / "events.json"
    path.write_text(json.dumps(events), encoding="utf-8")
    settings = yaml.safe_load(Path("config/default.yaml").read_text(encoding="utf-8"))
    repository = SqliteAnalysisRepository(workdir / "scale.db")
    repository.initialise()
    return AnalysisEngine(repository).run(source_for("json", path), settings)


def _is_attack(finding: Any) -> bool:
    return sum(1 for e in finding.evidence if e.startswith("A")) * 2 > len(finding.evidence)


def test_every_injected_attack_is_detected(outcome: Any) -> None:
    found = {f.rule_id for f in outcome.findings if _is_attack(f)}
    assert {"P-1", "P-2", "P-3", "P-4"} <= found


def test_background_traffic_stays_quiet(outcome: Any) -> None:
    false_alarms = [f for f in outcome.findings if not _is_attack(f)]
    assert len(false_alarms) <= MAX_FALSE_ALARMS, [f.title for f in false_alarms]


def test_no_injected_attack_is_marked_as_a_typing_mistake(outcome: Any) -> None:
    hints = hints_for(outcome.findings)
    assert not [f.title for f in outcome.findings if f.finding_id in hints and _is_attack(f)]


def test_ordinary_users_do_not_trigger_lateral_movement(outcome: Any) -> None:
    """Regression guard for the 598-false-alarm version of P-2."""
    lateral = [f for f in outcome.findings if f.rule_id == "P-2"]
    assert all(_is_attack(f) for f in lateral), [f.title for f in lateral]


def test_incidents_stay_bounded_on_a_busy_estate(outcome: Any) -> None:
    """Regression guard for the single 91,415-event incident."""
    largest = max(len(i.event_ids) for i in outcome.incidents)
    assert largest <= MAX_INCIDENT_EVENTS


def test_the_full_chain_outranks_every_false_alarm(outcome: Any) -> None:
    chain = [f for f in outcome.findings if f.rule_id == "P-4" and _is_attack(f)]
    false_alarms = [f for f in outcome.findings if not _is_attack(f)]
    assert chain
    assert all(chain[0].risk.score > f.risk.score for f in false_alarms)
