"""What-if analysis over one threshold at a time (EK-19)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from phantom_core.cli import main
from phantom_core.core.engine import AnalysisEngine
from phantom_core.core.sensitivity import nearby_values, sweep
from phantom_core.domain.errors import ConfigurationError
from phantom_core.ingest.collector import DataCollector
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "data" / "samples" / "demo.json"
FAILED = "correlation.failed_login_threshold"


def _failures(tmp_path: Path, count: int, actor: str = "u1") -> Path:
    path = tmp_path / "events.json"
    path.write_text(json.dumps([
        {"event_id": f"E{i}", "timestamp": f"2026-12-22T10:00:{i:02d}Z", "source": "auth",
         "asset_id": "LAB-01", "event_type": "login_failed", "severity": 2, "actor": actor}
        for i in range(count)
    ]), encoding="utf-8")
    return path


def _study(
    path: Path, settings: dict[str, Any], key: str, values: list[float] | None = None
) -> Any:
    return sweep(source_for("json", path), settings, [key], values).settings[0]


def test_the_exact_breaking_point_is_found(tmp_path: Path, settings: dict[str, Any]) -> None:
    """Four failures: found up to a threshold of 4, gone at 5."""
    study = _study(_failures(tmp_path, 4), settings, FAILED, [2, 3, 4, 5, 6])
    assert study.stable_range == (2, 4)
    (change,) = study.first_changes()
    assert change.value == 5
    assert [f.rule_id for f in change.lost] == ["P-1"]
    assert change.summary() == "at 5: -1 P-1"


def test_wider_evidence_is_the_same_finding(settings: dict[str, Any]) -> None:
    """Ids come from the evidence, so comparing ids would report a loss plus a gain."""
    for outcome in _study(DEMO, settings, "correlation.window_seconds", [300, 450]).outcomes:
        assert not outcome.lost and not outcome.new


def test_what_if_agrees_with_really_running_it(tmp_path: Path, settings: dict[str, Any]) -> None:
    from phantom_core.config import apply_overrides

    study = _study(DEMO, settings, FAILED, [2, 3, 6])
    for outcome in study.outcomes:
        repository = SqliteAnalysisRepository(tmp_path / f"{outcome.value}.db")
        repository.initialise()
        real = AnalysisEngine(repository).run(
            source_for("json", DEMO), apply_overrides(settings, {FAILED: outcome.value})
        )
        assert outcome.findings == len(real.findings)


def test_evaluate_gives_the_same_scores_as_run(tmp_path: Path, settings: dict[str, Any]) -> None:
    repository = SqliteAnalysisRepository(tmp_path / "a.db")
    repository.initialise()
    engine = AnalysisEngine(repository)
    ingest = DataCollector().collect(source_for("json", DEMO))
    hypothetical = engine.evaluate(ingest, settings)
    assert repository.list_runs() == (), "nothing is stored"
    real = engine.run(source_for("json", DEMO), settings)
    assert [(f.finding_id, f.risk) for f in hypothetical.findings] == [
        (f.finding_id, f.risk) for f in real.findings
    ]


def test_a_change_of_risk_level_counts(settings: dict[str, Any]) -> None:
    study = _study(DEMO, settings, "risk.tau", [45.0, 200.0])
    assert study.outcomes[1].level_changes > 0
    assert study.stable_range == (45, 45)


def test_settings_are_left_alone(settings: dict[str, Any]) -> None:
    before = json.dumps(settings, sort_keys=True)
    _study(DEMO, settings, FAILED)
    assert json.dumps(settings, sort_keys=True) == before


@pytest.mark.parametrize(
    ("key", "values", "message"),
    [
        ("correlation.nope", None, "not a number"),
        ("correlation.stages", None, "not a number"),
        ("ingest.reject_unknown_event_type", None, "not a number"),
        (FAILED, [2.5], "whole numbers"),
        (FAILED, [True], "finite numbers"),
        (FAILED, ["3"], "finite numbers"),
        (FAILED, [float("nan")], "finite numbers"),
        (FAILED, list(range(1, 60)), "at most"),
    ],
)
def test_bad_questions_are_refused(
    key: str, values: Any, message: str, settings: dict[str, Any]
) -> None:
    with pytest.raises(ConfigurationError, match=message):
        _study(DEMO, settings, key, values)


def test_nearby_values_surround_the_current_one() -> None:
    assert nearby_values(3) == [1, 2, 3, 4, 5, 6]
    assert nearby_values(1) == [1, 2, 3, 4]
    assert 7200 in nearby_values(7200) and min(nearby_values(7200)) == 3600
    assert 0.6 in nearby_values(0.6)


def test_a_failing_rule_is_not_reported_as_a_lost_finding(
    tmp_path: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from phantom_core.plugins.builtin.failed_login_threshold import FailedLoginThresholdPlugin

    def broken(*_: Any, **__: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(FailedLoginThresholdPlugin, "analyze", broken)
    with pytest.raises(ConfigurationError, match="boom"):
        _study(_failures(tmp_path, 4), settings, FAILED)


def test_cli_prints_a_table_and_stores_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "x.db"
    assert main(["--db", str(db), "sensitivity", str(DEMO)]) == 0
    out = capsys.readouterr().out
    assert "3 to 5" in out and "at 2: +1 P-1" in out
    assert not db.exists()


def test_cli_json_and_usage_errors(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sensitivity", str(DEMO), "--key", FAILED, "--values", "2,3", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [o["value"] for o in payload["settings"][0]["outcomes"]] == [2, 3]
    assert main(["sensitivity", str(DEMO), "--values", "2,3"]) == 2
    assert main(["sensitivity", str(DEMO), "--key", FAILED, "--values", "a,b"]) == 2
    assert "must be numbers" in capsys.readouterr().err
