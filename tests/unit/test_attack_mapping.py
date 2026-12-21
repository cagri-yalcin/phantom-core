"""MITRE ATT&CK labels: every rule has one, and every report carries it."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.attack import ATTACK_BY_RULE, techniques_for
from phantom_core.report.writers import CsvReportWriter, JsonReportWriter

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
TECHNIQUE_ID = re.compile(r"^T\d{4}(\.\d{3})?$")
TACTICS = {
    "Initial Access", "Execution", "Persistence", "Privilege Escalation", "Defense Evasion",
    "Credential Access", "Discovery", "Lateral Movement", "Collection", "Exfiltration", "Impact",
}


def _implemented_rules() -> set[str]:
    from phantom_core.correlate import graph
    from phantom_core.plugins.manager import discover_plugins

    rules = {rule for plugin in discover_plugins().values() for rule in plugin.rule_ids}
    rules |= {
        value for key, value in vars(graph).items()
        if key.startswith("RULE_") and isinstance(value, str)
    }
    return rules


def test_every_implemented_rule_is_mapped() -> None:
    assert set(ATTACK_BY_RULE) == _implemented_rules()


@pytest.mark.parametrize("rule_id", sorted(ATTACK_BY_RULE))
def test_entries_are_well_formed(rule_id: str) -> None:
    techniques = techniques_for(rule_id)
    assert techniques
    for technique in techniques:
        assert TECHNIQUE_ID.match(technique.technique_id), technique
        assert technique.tactic in TACTICS
        assert technique.name


def test_an_unknown_rule_reports_no_technique() -> None:
    """A third-party plugin without an entry still works; it is just unlabelled."""
    assert techniques_for("X-99") == ()


@pytest.fixture(scope="module")
def demo_result(tmp_path_factory: pytest.TempPathFactory) -> Any:
    import yaml

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    repository = SqliteAnalysisRepository(tmp_path_factory.mktemp("attack") / "a.db")
    repository.initialise()
    return AnalysisEngine(repository).run(
        source_for("json", ROOT / "data" / "samples" / "demo.json"), settings
    )


def test_json_report_labels_each_finding(demo_result: Any) -> None:
    payload = json.loads(JsonReportWriter().write(demo_result))
    assert payload["findings"]
    for finding in payload["findings"]:
        expected = [t.technique_id for t in techniques_for(finding["rule_id"])]
        assert [t["technique_id"] for t in finding["attack"]] == expected


def test_csv_report_has_an_attack_column(demo_result: Any) -> None:
    rows = list(csv.reader(io.StringIO(CsvReportWriter().write(demo_result))))
    header = rows[0]
    column = header.index("attack_techniques")
    rule = header.index("rule_id")
    findings = [r for r in rows[1:] if len(r) == len(header)]
    assert findings
    for row in findings:
        expected = ";".join(t.technique_id for t in techniques_for(row[rule]))
        assert row[column] == expected


def test_labels_do_not_touch_the_score(demo_result: Any) -> None:
    """The mapping is reporting only: no contribution is named after it."""
    names = {c.name for f in demo_result.findings for c in f.risk.contributions}
    assert not any("attack" in name for name in names)
