"""Command line interface: the surface most people actually touch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from phantom_core.cli import EXIT_ERROR, EXIT_FINDINGS, EXIT_OK, main

pytestmark = pytest.mark.integration

CONFIG = Path("config/default.yaml")


def _run(*args: str, database: Path) -> int:
    return main(["--config", str(CONFIG), "--db", str(database), *args])


def test_plugins_subcommand_lists_rules(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run("plugins", database=database) == EXIT_OK
    out = capsys.readouterr().out
    assert "failed_login_threshold" in out
    assert "sustained_pressure" in out
    assert "P-6" in out


def test_analyze_writes_a_json_report(
    database: Path, tmp_path: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.json"
    assert _run("analyze", str(acceptance_csv), "--out", str(report), database=database) == EXIT_OK
    capsys.readouterr()

    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["summary"] == {
        "valid_events": 5,
        "duplicate_records": 1,
        "invalid_records": 1,
        "total_records": 7,
        "incidents": 2,
        "findings": 1,
    }


def test_analyze_writes_a_csv_report(
    database: Path, tmp_path: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.csv"
    assert (
        _run(
            "analyze", str(acceptance_csv), "--report", "csv", "--out", str(report),
            database=database,
        )
        == EXIT_OK
    )
    capsys.readouterr()
    body = report.read_text(encoding="utf-8")
    assert "risk_justification" in body
    assert "E01;E02;E03" in body


def test_format_is_inferred_from_the_extension(
    database: Path, acceptance_json: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run("analyze", str(acceptance_json), database=database) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["valid_events"] == 5


def test_fail_on_returns_a_non_zero_exit_for_gating(
    database: Path, acceptance_csv: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Lets a pipeline gate on findings without parsing the report."""
    report = tmp_path / "r.json"
    code = _run(
        "analyze", str(acceptance_csv), "--out", str(report), "--fail-on", "medium",
        database=database,
    )
    capsys.readouterr()
    assert code == EXIT_FINDINGS


def test_a_file_without_one_valid_record_is_not_a_clean_result(
    database: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A CSV read as JSON gave "0 findings, exit 0": a gate would have let it pass."""
    command = ["analyze", str(acceptance_csv), "--format", "json"]
    assert _run(*command, database=database) == EXIT_OK
    assert "nothing was analysed" in capsys.readouterr().err
    assert _run(*command, "--fail-on", "critical", database=database) == EXIT_ERROR


def test_fail_on_above_the_highest_finding_still_succeeds(
    database: Path, acceptance_csv: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "r.json"
    code = _run(
        "analyze", str(acceptance_csv), "--out", str(report), "--fail-on", "critical",
        database=database,
    )
    capsys.readouterr()
    assert code == EXIT_OK


def test_set_override_changes_the_result(
    database: Path, acceptance_csv: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "r.json"
    assert (
        _run(
            "analyze", str(acceptance_csv), "--out", str(report),
            "--set", "correlation.window_seconds=30", database=database,
        )
        == EXIT_OK
    )
    capsys.readouterr()
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["summary"]["findings"] == 0


def test_malformed_override_is_reported(
    database: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _run("analyze", str(acceptance_csv), "--set", "nonsense", database=database)
    assert code == EXIT_ERROR
    assert "key=value" in capsys.readouterr().err


def test_explicit_reference_time_is_honoured(
    database: Path, acceptance_csv: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """--now exists so scoring never depends on when the command was typed."""
    report = tmp_path / "r.json"
    assert (
        _run(
            "analyze", str(acceptance_csv), "--out", str(report),
            "--now", "2026-06-01T00:00:00Z", database=database,
        )
        == EXIT_OK
    )
    capsys.readouterr()
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["run"]["reference_time"].startswith("2026-06-01")
    recency = next(
        c
        for c in payload["findings"][0]["risk"]["contributions"]
        if c["name"] == "recency_decay"
    )
    assert recency["value"] < -5


def test_runs_subcommand_lists_stored_runs(
    database: Path, acceptance_csv: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run("analyze", str(acceptance_csv), "--out", str(tmp_path / "r.json"), database=database)
    capsys.readouterr()
    assert _run("runs", database=database) == EXIT_OK
    assert "fingerprint" in capsys.readouterr().out


def test_runs_subcommand_on_an_empty_database(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run("runs", database=database) == EXIT_OK
    assert "no runs stored" in capsys.readouterr().out


def test_diff_attributes_a_configuration_change(
    database: Path, acceptance_csv: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from phantom_core.persist import open_repository

    _run("analyze", str(acceptance_csv), "--out", str(tmp_path / "a.json"), database=database)
    _run(
        "analyze", str(acceptance_csv), "--out", str(tmp_path / "b.json"),
        "--set", "risk.tau=30.0", database=database,
    )
    capsys.readouterr()

    repository = open_repository(database)
    runs = repository.list_runs()
    assert len(runs) == 2

    assert _run("diff", runs[1].run_id, runs[0].run_id, database=database) == EXIT_OK
    out = capsys.readouterr().out
    assert "config_hash" in out
    assert "~" in out


def test_diff_with_an_unknown_run_fails_cleanly(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run("diff", "run-a", "run-b", database=database) == EXIT_ERROR
    assert "run not found" in capsys.readouterr().err


def test_unreadable_source_exits_with_an_error_code(
    database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.csv"
    assert _run("analyze", str(missing), database=database) == EXIT_ERROR
    assert "SOURCE_UNREADABLE" in capsys.readouterr().err


def test_missing_config_is_reported(database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--config", "no/such/config.yaml", "--db", str(database), "runs"])
    assert code == EXIT_ERROR
    assert "CONFIGURATION_ERROR" in capsys.readouterr().err


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert "phantom-core" in capsys.readouterr().out


def test_explain_prints_the_top_finding(
    database: Path, tmp_path: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "r.json"
    assert _run("analyze", str(acceptance_csv), "--out", str(report), database=database) == 0
    run_id = json.loads(report.read_text(encoding="utf-8"))["run"]["run_id"]
    capsys.readouterr()
    assert _run("explain", run_id, database=database) == 0
    out = capsys.readouterr().out
    assert "55.46" in out and "source: template (rule-based)" in out
