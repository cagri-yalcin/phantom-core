"""Analyst decisions (ADR-15): scope, history, roles, and what they must not touch."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.api.auth import KeyStore, Role
from phantom_core.cli import main
from phantom_core.config import apply_overrides
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import AnalysisResult, Verdict
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.writers import writer_for
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration


def _run(
    repository: SqliteAnalysisRepository, path: Path, settings: dict[str, Any]
) -> AnalysisResult:
    return AnalysisEngine(repository).run(source_for("csv", path), settings)


def _decide(
    repository: SqliteAnalysisRepository, result: AnalysisResult, verdict: Verdict, note: str = ""
) -> str:
    from datetime import datetime, timezone

    finding_id = result.findings[0].finding_id
    repository.add_decision(
        result.run.run_id, finding_id, verdict,
        note=note, decided_by="t", decided_at=datetime.now(timezone.utc),
    )
    return finding_id


def test_a_decision_changes_neither_score_nor_fingerprint_nor_report(
    repository: SqliteAnalysisRepository, acceptance_csv: Path, settings: dict[str, Any]
) -> None:
    before = _run(repository, acceptance_csv, settings)
    _decide(repository, before, Verdict.FALSE_POSITIVE)
    after = _run(repository, acceptance_csv, settings)
    assert after.run.fingerprint == before.run.fingerprint
    assert after.findings == before.findings
    writer = writer_for("csv")
    assert writer.write(after) == writer.write(before)


def test_a_decision_survives_a_rerun_and_a_config_change(
    repository: SqliteAnalysisRepository, acceptance_csv: Path, settings: dict[str, Any]
) -> None:
    first = _run(repository, acceptance_csv, settings)
    finding_id = _decide(repository, first, Verdict.CONFIRMED)
    again = _run(repository, acceptance_csv, settings)
    assert finding_id in repository.current_decisions(again.run.run_id)
    changed = _run(
        repository, acceptance_csv,
        apply_overrides(settings, {"correlation.failed_login_threshold": 2}),
    )
    assert changed.run.run_id != first.run.run_id
    assert finding_id in repository.current_decisions(changed.run.run_id)


def test_a_decision_does_not_leak_to_other_data_with_the_same_event_ids(
    repository: SqliteAnalysisRepository,
    acceptance_csv: Path,
    settings: dict[str, Any],
    tmp_path: Path,
) -> None:
    """The finding id covers event ids only; the evidence digest covers their content."""
    first = _run(repository, acceptance_csv, settings)
    finding_id = _decide(repository, first, Verdict.FALSE_POSITIVE)
    actor = next(
        e.actor for e in first.ingest.events if e.event_id in first.findings[0].evidence
    )
    other_file = tmp_path / "other.csv"
    other_file.write_text(
        acceptance_csv.read_text(encoding="utf-8").replace(actor, "someone-else"),
        encoding="utf-8",
    )
    other = _run(repository, other_file, settings)
    assert finding_id in {f.finding_id for f in other.findings}, "the ids must collide"
    assert finding_id not in repository.current_decisions(other.run.run_id)
    assert repository.decision_history(other.run.run_id, finding_id) == ()
    # And the original keeps its own.
    assert finding_id in repository.current_decisions(first.run.run_id)


def test_history_is_append_only_and_the_summary_counts_the_latest(
    repository: SqliteAnalysisRepository, acceptance_csv: Path, settings: dict[str, Any]
) -> None:
    result = _run(repository, acceptance_csv, settings)
    finding_id = _decide(repository, result, Verdict.FALSE_POSITIVE, "test account")
    _decide(repository, result, Verdict.CONFIRMED, "it was not")
    history = repository.decision_history(result.run.run_id, finding_id)
    assert [(d.verdict, d.note) for d in history] == [
        (Verdict.FALSE_POSITIVE, "test account"),
        (Verdict.CONFIRMED, "it was not"),
    ]
    (rule,) = repository.triage_summary()
    assert (rule.confirmed, rule.false_positive, rule.precision) == (1, 0, 1.0)
    _decide(repository, result, Verdict.OPEN)
    assert repository.triage_summary() == ()


# ------------------------------------------------------------------- API


@pytest.fixture
def analysed(
    repository: SqliteAnalysisRepository, acceptance_csv: Path, settings: dict[str, Any]
) -> AnalysisResult:
    return _run(repository, acceptance_csv, settings)


def _url(result: AnalysisResult, finding_id: str | None = None) -> str:
    finding = finding_id or result.findings[0].finding_id
    return f"/api/v1/analyses/{result.run.run_id}/findings/{finding}/decisions"


def test_api_round_trip(
    analysed: AnalysisResult, database: Path, settings: dict[str, Any]
) -> None:
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(app, base_url="http://127.0.0.1") as client:
        url = _url(analysed)
        body = {"verdict": "false_positive", "note": " scanner ", "decided_by": "mallory"}
        created = client.post(url, json=body)
        assert created.status_code == 201
        assert created.json()["note"] == "scanner"
        assert created.json()["decided_by"] == "local"  # the client cannot choose it
        findings = client.get(f"/api/v1/analyses/{analysed.run.run_id}/findings").json()
        decisions = {f["finding_id"]: f["decision"] for f in findings["findings"]}
        assert decisions[analysed.findings[0].finding_id]["verdict"] == "false_positive"
        assert len(client.get(url).json()["decisions"]) == 1
        (rule,) = client.get("/api/v1/triage/summary").json()["rules"]
        assert rule["precision"] == 0.0

        assert client.post(url, json={"verdict": "maybe"}).status_code == 422
        assert client.post(url, json={"verdict": "open", "note": "x" * 1001}).status_code == 422
        assert (
            client.post(url, json={"verdict": "open", "note": "\x1b[2J"}).status_code == 422
        )
        missing = _url(analysed, "0" * 16)
        assert client.post(missing, json={"verdict": "open"}).status_code == 404
        assert client.get(missing).status_code == 404


def test_roles_and_attribution(
    analysed: AnalysisResult, database: Path, settings: dict[str, Any]
) -> None:
    store = KeyStore(database)
    _, viewer = store.create("wall", Role.VIEWER)
    record, analyst = store.create("ayse", Role.ANALYST)
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES], auth_enabled=True)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        url, body = _url(analysed), {"verdict": "confirmed"}
        assert client.post(url, json=body).status_code == 401
        refused = client.post(url, json=body, headers={"X-API-Key": viewer})
        assert refused.status_code == 403
        assert client.get(url, headers={"X-API-Key": viewer}).json()["decisions"] == []
        accepted = client.post(url, json=body, headers={"X-API-Key": analyst})
        assert accepted.json()["decided_by"] == f"ayse ({record.key_id})"


# ------------------------------------------------------------------- CLI


def test_cli(
    analysed: AnalysisResult, database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, finding_id = analysed.run.run_id, analysed.findings[0].finding_id

    def cli(*args: str) -> tuple[int, str]:
        code = main(["--db", str(database), "triage", *args])
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    assert "no decisions recorded" in cli("summary")[1]
    assert cli("set", run_id, finding_id, "confirmed", "--note", "gerçek")[0] == 0
    assert "confirmed" in cli("list", run_id)[1]
    assert "gerçek" in cli("history", run_id, finding_id)[1]
    assert "1.00" in cli("summary")[1]
    code, output = cli("set", run_id, finding_id, "open", "--note", "\x1b[31m")
    assert code == 2 and "VALIDATION_ERROR" in output
    assert cli("list", "nope")[0] == 2
    assert cli("set", run_id, "nope", "open")[0] == 2


# ------------------------------------------------------------------- hints (ADR-17)


def _typing_mistakes(tmp_path: Path) -> Path:
    """Two people: one mistypes and gets in each time, one only fails."""
    lines = ["event_id,timestamp,source,asset_id,event_type,severity,actor"]
    for i, kind in enumerate(["login_failed", "login_success"] * 3):
        lines.append(f"T-{i},2026-04-01T09:0{i // 3}:{i % 3 * 20:02d}Z,auth,SRV-1,{kind},1,ayse")
    for i in range(3):
        lines.append(f"G-{i},2026-04-01T15:00:{i * 9:02d}Z,auth,SRV-2,login_failed,1,mehmet")
    path = tmp_path / "typing.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_hint_reaches_the_api_and_the_cli_after_a_round_trip_through_storage(
    repository: SqliteAnalysisRepository,
    database: Path,
    settings: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = _run(repository, _typing_mistakes(tmp_path), settings)
    url = f"/api/v1/analyses/{result.run.run_id}/findings"
    with TestClient(
        create_app(settings, database, allowed_source_dirs=[SAMPLES]),
        base_url="http://127.0.0.1",
    ) as client:
        body = client.get(url).json()["findings"]
    hinted = {f["title"].split("'")[1]: f["hint"] for f in body if f["rule_id"] == "P-1"}
    assert hinted["ayse"]["kind"] == "login_between_failures"
    assert hinted["mehmet"] is None

    assert main(["--db", str(database), "triage", "list", result.run.run_id]) == 0
    assert capsys.readouterr().out.count("Yazım hatası olabilir") == 1
