"""Triage hints on P-1 (ADR-17): what they say, and when they must stay silent."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import Event, Finding
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.plugins.builtin.failed_login_threshold import failure_run
from phantom_core.report.hints import hints_for
from phantom_core.report.writers import writer_for

pytestmark = pytest.mark.unit

START = datetime(2026, 4, 1, 9, 0, tzinfo=timezone.utc)
SETTINGS = yaml.safe_load(Path("config/default.yaml").read_text(encoding="utf-8"))


def _rows(pattern: str, step: int = 20, actor: str = "ayse") -> list[dict[str, Any]]:
    """F is a failed login, S a successful one, C a changed file."""
    kinds = {"F": "login_failed", "S": "login_success", "C": "privilege_change"}
    return [
        {
            "event_id": f"{actor}-{i:03d}",
            "timestamp": (START + timedelta(seconds=i * step)).isoformat(),
            "source": "auth",
            "asset_id": "SRV-1",
            "event_type": kinds[letter],
            "severity": 1,
            "actor": actor,
        }
        for i, letter in enumerate(pattern)
    ]


def _run(tmp_path: Path, rows: list[dict[str, Any]]) -> Any:
    source = tmp_path / "events.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    repository = SqliteAnalysisRepository(tmp_path / "h.db")
    repository.initialise()
    return AnalysisEngine(repository).run(source_for("json", source), SETTINGS)


def _event(second: int, kind: str) -> Event:
    return Event(
        f"{kind}{second}", START + timedelta(seconds=second), "auth", "SRV-1", kind, 1, "ayse"
    )


def test_typing_mistakes_keep_the_finding_and_gain_a_hint(tmp_path: Path) -> None:
    result = _run(tmp_path, _rows("FSFSFS"))
    [finding] = [f for f in result.findings if f.rule_id == "P-1"]
    hint = hints_for(result.findings)[finding.finding_id]
    assert "2 successful logins" in hint.text
    assert "never more than 1 in a row" in hint.text


@pytest.mark.parametrize("pattern", ["FFF", "FFFS", "SFFF", "FSFFF", "FFFSF", "FFFFFFSFF"])
def test_three_failures_in_a_row_never_get_a_hint(tmp_path: Path, pattern: str) -> None:
    result = _run(tmp_path, _rows(pattern))
    assert any(f.rule_id == "P-1" for f in result.findings)
    assert hints_for(result.findings) == {}


def test_somebody_elses_login_does_not_excuse_the_failures(tmp_path: Path) -> None:
    result = _run(tmp_path, _rows("FFF") + _rows("SSSSSS", step=9, actor="mehmet"))
    assert any(f.rule_id == "P-1" for f in result.findings)
    assert hints_for(result.findings) == {}


def test_no_hint_when_another_rule_fired_in_the_same_incident() -> None:
    details = {"longest_failure_run": 1, "logins_between": 2, "threshold": 3}
    typo = Finding("a", "P-1", "p", "t", ("e1",), incident_id="i1", details=details)
    chain = Finding("b", "P-4", "p", "t", ("e2",), incident_id="i1")
    elsewhere = Finding("c", "P-4", "p", "t", ("e3",), incident_id="i2")
    assert set(hints_for([typo, elsewhere])) == {"a"}
    assert hints_for([typo, chain]) == {}


def test_findings_stored_before_this_version_get_no_hint() -> None:
    old = Finding("a", "P-1", "p", "t", ("e1",), details={"threshold": 3, "count": 3})
    assert hints_for([old]) == {}


def test_equal_timestamps_do_not_make_a_burst_look_harmless() -> None:
    """One-second logs: the order inside a second is unknown."""
    failures = [_event(s, "login_failed") for s in (0, 1, 2)]
    logins = [_event(s, "login_success") for s in (0, 1, 2)]
    assert failure_run(failures, logins) == (3, 0)


def test_the_hint_changes_no_score_and_reaches_both_reports(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    typed = _run(tmp_path / "a", _rows("FSFSF"))
    # The same failures at the same moments, without the logins between them.
    only_failures = [r for r in _rows("FSFSF") if r["event_type"] == "login_failed"]
    guessed = _run(tmp_path / "b", only_failures)
    [one] = [f for f in typed.findings if f.rule_id == "P-1"]
    [two] = [f for f in guessed.findings if f.rule_id == "P-1"]
    assert one.finding_id == two.finding_id
    prior = [r.risk.contribution("rule_prior").value for r in (one, two)]
    assert prior[0] == prior[1]
    assert not any("hint" in c.name for c in one.risk.contributions)

    exported = json.loads(writer_for("json").write(typed))["findings"]
    assert [f["hint"]["kind"] for f in exported if f["rule_id"] == "P-1"] == [
        "login_between_failures"
    ]
    header, row = list(csv.reader(io.StringIO(writer_for("csv").write(typed))))[:2]
    assert "Possibly a typing mistake" in row[header.index("hint")]
