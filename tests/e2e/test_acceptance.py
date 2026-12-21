"""The contract's minimum acceptance scenarios, AC-1 to AC-6.

These are the checks the challenge guide publishes. They run the real pipeline
over the sample from the guide, through the real database, with no fakes.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import RunStatus
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.writers import writer_for

pytestmark = pytest.mark.e2e

COUNTED_TABLES = (
    "runs", "events", "rejected_records", "duplicate_records", "incidents",
    "findings", "finding_evidence", "contributions", "plugin_runs",
)


def _row_counts(database: Path) -> dict[str, int]:
    connection = sqlite3.connect(database)
    try:
        return {
            table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in COUNTED_TABLES
        }
    finally:
        connection.close()


def test_acceptance_ingest(
    repository: SqliteAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """AC-1: 7 records yield 5 valid unique events, 1 duplicate, 1 invalid."""
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    assert result.run.status is RunStatus.COMPLETED
    assert result.ingest.total_records == 7
    assert result.ingest.valid_count == 5
    assert result.ingest.duplicate_count == 1
    assert result.ingest.invalid_count == 1
    assert len({e.event_id for e in result.ingest.events}) == 5


def test_acceptance_correlation(
    repository: SqliteAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """AC-2: three failed logins for one actor and asset within five minutes correlate."""
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    contract_findings = [f for f in result.findings if f.rule_id == "P-1"]
    assert len(contract_findings) == 1
    finding = contract_findings[0]
    assert finding.details["actor"] == "u1"
    assert finding.details["asset_id"] == "LAB-01"
    assert finding.details["count"] == 3
    assert float(finding.details["span_seconds"]) <= 300


def test_acceptance_evidence(
    repository: SqliteAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """AC-4: the finding keeps evidence ids E01, E02 and E03."""
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    finding = next(f for f in result.findings if f.rule_id == "P-1")
    assert finding.evidence == ("E01", "E02", "E03")

    stored_events = {e.event_id for e in repository.get_events(result.run.run_id)}
    assert set(finding.evidence) <= stored_events


def test_acceptance_risk(
    repository: SqliteAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """AC-3: a bounded, explained, reproducible score."""
    engine = AnalysisEngine(repository)
    first = engine.run(source_for("csv", acceptance_csv), settings)
    finding = next(f for f in first.findings if f.rule_id == "P-1")

    assert finding.risk is not None
    assert 0.0 <= finding.risk.score <= 100.0
    assert finding.risk.contributions
    assert all(c.reason.strip() for c in finding.risk.contributions)
    assert finding.risk.raw == pytest.approx(
        sum(c.value for c in finding.risk.contributions), abs=1e-6
    )

    second = engine.run(source_for("csv", acceptance_csv), settings)
    repeat = next(f for f in second.findings if f.rule_id == "P-1")
    assert repeat.risk is not None
    assert repeat.risk.score == finding.risk.score


def test_acceptance_report(
    repository: SqliteAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """AC-5: the report shows the three counts, the findings and the risk reasons."""
    import json

    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)

    payload = json.loads(writer_for("json").write(result))
    assert payload["summary"]["valid_events"] == 5
    assert payload["summary"]["duplicate_records"] == 1
    assert payload["summary"]["invalid_records"] == 1
    assert payload["findings"][0]["risk"]["contributions"]
    assert payload["rejected_records"][0]["reasons"]

    csv_report = writer_for("csv").write(result)
    assert "risk_justification" in csv_report
    assert "E01;E02;E03" in csv_report
    assert "invalid_records,1" in csv_report


def test_acceptance_rerun_idempotent(
    repository: SqliteAnalysisRepository,
    settings: dict[str, Any],
    database: Path,
    acceptance_csv: Path,
    acceptance_json: Path,
) -> None:
    """AC-6: same data and settings give the same result, and records do not grow.

    The third run feeds the same events as JSON rather than CSV, which also
    proves the data hash ignores file name and record order (ARCHITECTURE 11).
    """
    engine = AnalysisEngine(repository)

    first = engine.run(source_for("csv", acceptance_csv), settings)
    counts_after_first = _row_counts(database)

    second = engine.run(source_for("csv", acceptance_csv), settings)
    counts_after_second = _row_counts(database)

    third = engine.run(source_for("json", acceptance_json), settings)
    counts_after_third = _row_counts(database)

    assert first.run.run_id == second.run.run_id == third.run.run_id
    assert (
        first.run.fingerprint.value
        == second.run.fingerprint.value
        == third.run.fingerprint.value
    )
    assert counts_after_first == counts_after_second == counts_after_third

    def scores(result: Any) -> list[tuple[str, float]]:
        return sorted(
            (f.finding_id, f.risk.score) for f in result.findings if f.risk is not None
        )

    assert scores(first) == scores(second) == scores(third)


def test_a_changed_setting_is_attributed_not_silent(
    repository: SqliteAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """US-08: 'why did the score change?' must be answerable from the record."""
    from phantom_core.config import apply_overrides

    engine = AnalysisEngine(repository)
    baseline = engine.run(source_for("csv", acceptance_csv), settings)
    tweaked = engine.run(
        source_for("csv", acceptance_csv),
        apply_overrides(settings, {"risk.tau": 30.0}),
    )

    assert baseline.run.run_id != tweaked.run.run_id
    assert baseline.run.fingerprint.differences(tweaked.run.fingerprint) == ("config_hash",)

    before = next(f for f in baseline.findings if f.rule_id == "P-1")
    after = next(f for f in tweaked.findings if f.rule_id == "P-1")
    assert before.risk is not None and after.risk is not None
    assert before.finding_id == after.finding_id
    assert after.risk.score > before.risk.score
    assert after.risk.raw == pytest.approx(before.risk.raw)
