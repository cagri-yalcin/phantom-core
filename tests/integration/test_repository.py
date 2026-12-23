"""Storage adapter: persistence, idempotency and error translation."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import StorageError
from phantom_core.domain.models import RunStatus
from phantom_core.ingest.readers import source_for
from phantom_core.persist import SqlAnalysisRepository, open_repository

pytestmark = pytest.mark.integration


def test_initialise_is_idempotent(database: Path) -> None:
    repository = open_repository(database)
    repository.initialise()
    repository.initialise()
    assert repository.list_runs() == ()


def test_round_trip_preserves_findings_and_contributions(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    stored = repository.get_findings(result.run.run_id)

    assert len(stored) == len(result.findings)
    original = {f.finding_id: f for f in result.findings}
    for finding in stored:
        reference = original[finding.finding_id]
        assert finding.evidence == reference.evidence
        assert reference.risk is not None and finding.risk is not None
        assert finding.risk.score == reference.risk.score
        assert finding.risk.level == reference.risk.level
        assert len(finding.risk.contributions) == len(reference.risk.contributions)
        assert all(c.reason for c in finding.risk.contributions)


def test_evidence_order_survives_the_round_trip(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    (finding,) = repository.get_findings(result.run.run_id)
    assert finding.evidence == ("E01", "E02", "E03")


def test_rejected_records_keep_every_reason(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    summary = repository.get_ingest_summary(result.run.run_id)
    assert summary is not None
    assert summary.invalid_count == 1
    assert len(summary.rejected[0].reasons) == 2


def test_welford_baseline_matches_the_textbook_result(
    repository: SqlAnalysisRepository,
) -> None:
    for observation in (3.0, 5.0, 4.0):
        repository.update_baselines([("actor_asset", "u1|LAB-01", "P-1", observation)])
    count, mean, variance = repository.baseline_for("actor_asset", "u1|LAB-01", "P-1")
    assert count == 3
    assert mean == pytest.approx(4.0)
    assert variance == pytest.approx(1.0)


def test_the_loser_of_a_race_gets_the_id_that_was_stored_first(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """No threads: the second caller simply never heard of the first."""
    first = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings).run
    late = replace(first, run_id="run-late", created_at=first.created_at + timedelta(hours=1))
    stored = repository.create_run(late)
    assert (stored.run_id, stored.created_at) == (first.run_id, first.created_at)
    assert [r.run_id for r in repository.list_runs()] == [first.run_id]


def test_unseen_baseline_reports_no_samples(repository: SqlAnalysisRepository) -> None:
    assert repository.baseline_for("actor_asset", "nobody|nowhere", "P-1") == (0, 0.0, 0.0)


def test_baseline_digest_changes_only_when_the_baseline_changes(
    repository: SqlAnalysisRepository,
) -> None:
    empty = repository.baseline_digest()
    repository.update_baselines([("actor_asset", "u1|LAB-01", "P-1", 3.0)])
    after = repository.baseline_digest()
    assert empty != after
    assert after == repository.baseline_digest()


def test_orphaned_runs_are_recovered_rather_than_left_running(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    result = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    repository.update_run_status(result.run.run_id, RunStatus.RUNNING)

    assert repository.reset_orphaned_runs() == 1
    recovered = repository.get_run(result.run.run_id)
    assert recovered is not None
    assert recovered.status is RunStatus.FAILED
    assert recovered.error_message == "run was interrupted before completion"


def test_a_missing_run_is_absent_not_an_exception(
    repository: SqlAnalysisRepository,
) -> None:
    assert repository.get_run("run-nope") is None


def test_an_unreachable_database_raises_a_storage_error(tmp_path: Path) -> None:
    """Infrastructure failures must not leak ``sqlite3`` types into the core."""
    unreachable = tmp_path / "no_such_directory" / "phantom.db"
    with pytest.raises(StorageError):
        open_repository(unreachable).initialise()


def test_run_alias_resolves_to_the_canonical_run(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    """A job queued under one id must stay pollable after the engine reuses a run."""
    first = AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    second = AnalysisEngine(repository).run(
        source_for("csv", acceptance_csv), settings, run_id="job-abc123"
    )
    assert second.run.run_id == first.run.run_id
    assert repository.resolve_run_id("job-abc123") == first.run.run_id
    resolved = repository.get_run("job-abc123")
    assert resolved is not None
    assert resolved.run_id == first.run.run_id


def test_list_runs_is_ordered_and_bounded(
    repository: SqlAnalysisRepository, settings: dict[str, Any], acceptance_csv: Path
) -> None:
    AnalysisEngine(repository).run(source_for("csv", acceptance_csv), settings)
    runs = repository.list_runs(limit=1)
    assert len(runs) == 1
    assert isinstance(runs[0].created_at, datetime)
    assert runs[0].created_at.tzinfo is not None
    assert runs[0].created_at <= datetime.now(tz=timezone.utc)
