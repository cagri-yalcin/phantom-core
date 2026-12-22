"""P-8 and P-9: failures that no single asset or minute shows (EK-20)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from phantom_core.config import apply_overrides
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import Finding
from phantom_core.ingest.collector import DataCollector
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.attack import techniques_for

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def _event(
    i: int, second: int, actor: str, asset: str, kind: str = "login_failed"
) -> dict[str, Any]:
    clock = f"{8 + second // 3600:02d}:{second // 60 % 60:02d}:{second % 60:02d}"
    return {"event_id": f"E{i}", "timestamp": f"2026-12-22T{clock}Z", "source": "auth",
            "asset_id": asset, "event_type": kind, "severity": 2, "actor": actor}


def _findings(
    tmp_path: Path, settings: dict[str, Any], events: list[dict[str, Any]]
) -> list[Finding]:
    path = tmp_path / "events.json"
    path.write_text(json.dumps(events), encoding="utf-8")
    engine = AnalysisEngine(SqliteAnalysisRepository(tmp_path / "unused.db"))
    result = engine.evaluate(DataCollector().collect(source_for("json", path)), settings)
    assert not [r.error for r in result.plugin_runs if r.error]
    return list(result.findings)


def _rules(findings: list[Finding]) -> list[str]:
    return sorted(f.rule_id for f in findings)


def test_failures_of_one_account_are_added_up_across_assets(
    tmp_path: Path, settings: dict[str, Any]
) -> None:
    events = [_event(i, i * 60, "admin", f"S{i}") for i in range(15)]
    (finding,) = _findings(tmp_path, settings, events)
    assert finding.rule_id == "P-8"
    assert finding.details["actor"] == "admin"
    assert finding.details["distinct_assets"] == 15
    assert len(finding.evidence) == 15
    assert finding.risk is not None and finding.risk.score > 0
    assert _findings(tmp_path, settings, events[:14]) == []


def test_one_asset_alone_is_left_to_p6(tmp_path: Path, settings: dict[str, Any]) -> None:
    events = [_event(i, i * 200, "admin", "S1") for i in range(20)]
    events.append(_event(99, 4100, "admin", "S2"))
    assert _rules(_findings(tmp_path, settings, events)) == ["P-6"]


def test_other_accounts_do_not_count_towards_it(tmp_path: Path, settings: dict[str, Any]) -> None:
    events = [_event(i, i * 60, f"u{i % 3}", f"S{i}") for i in range(30)]
    assert "P-8" not in _rules(_findings(tmp_path, settings, events))


def test_accounts_that_never_got_in_are_counted_over_hours(
    tmp_path: Path, settings: dict[str, Any]
) -> None:
    events = [_event(i, i * 400, f"u{i}", "S1") for i in range(12)]
    (finding,) = _findings(tmp_path, settings, events)
    assert (finding.rule_id, finding.details["asset_id"]) == ("P-9", "S1")
    assert finding.details["distinct_actors"] == 12
    assert _findings(tmp_path, settings, events[:11]) == []


def test_people_who_then_log_in_are_not_counted(tmp_path: Path, settings: dict[str, Any]) -> None:
    events = [_event(i, i * 280, f"u{i}", "S1") for i in range(24)]
    recovered = [
        _event(100 + i, i * 280 + 20, f"u{i}", "S1", "login_success") for i in range(24) if i % 8
    ]
    assert "P-9" in _rules(_findings(tmp_path, settings, events))
    assert _findings(tmp_path, settings, events + recovered) == []


def test_a_login_elsewhere_or_much_later_does_not_clear_it(
    tmp_path: Path, settings: dict[str, Any]
) -> None:
    events = [_event(i, i * 400, f"u{i}", "S1") for i in range(12)]
    elsewhere = [_event(100 + i, i * 400 + 20, f"u{i}", "S2", "login_success") for i in range(12)]
    later = [_event(200 + i, i * 400 + 900, f"u{i}", "S1", "login_success") for i in range(12)]
    assert "P-9" in _rules(_findings(tmp_path, settings, events + elsewhere + later))


def test_fast_spraying_is_left_to_p3(tmp_path: Path, settings: dict[str, Any]) -> None:
    events = [_event(i, i * 20, f"u{i}", "S1") for i in range(20)]
    assert _rules(_findings(tmp_path, settings, events)) == ["P-3"]


def test_the_threshold_is_a_setting(tmp_path: Path, settings: dict[str, Any]) -> None:
    events = [_event(i, i * 400, f"u{i}", "S1") for i in range(12)]
    strict = apply_overrides(settings, {"correlation.slow_spray_distinct_actors": 13})
    assert _findings(tmp_path, strict, events) == []


def test_both_rules_carry_an_attack_technique() -> None:
    assert [t.technique_id for t in techniques_for("P-8")] == ["T1110.001"]
    assert [t.technique_id for t in techniques_for("P-9")] == ["T1110.003"]


def test_ordinary_days_do_not_trigger_them(tmp_path: Path, settings: dict[str, Any]) -> None:
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from generate_benchmark_data import generate

    for seed in (4, 19):  # the two noisiest of the twenty measured days
        found = _rules(_findings(tmp_path, settings, generate(100_000, seed)[0]))
        assert not {"P-8", "P-9"} & set(found)
