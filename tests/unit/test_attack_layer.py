"""ATT&CK Navigator layer export: valid for the Navigator, true to the run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.attack import techniques_for
from phantom_core.report.writers import AttackLayerWriter, writer_for

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
#: Layer format 4.5: technique fields the Navigator knows. Anything else is a typo.
TECHNIQUE_FIELDS = {
    "techniqueID", "tactic", "score", "color", "comment", "enabled", "metadata",
    "showSubtechniques",
}


def _run(tmp_path: Path, sample: str, fmt: str) -> Any:
    import yaml

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    repository = SqliteAnalysisRepository(tmp_path / "l.db")
    repository.initialise()
    return AnalysisEngine(repository).run(
        source_for(fmt, ROOT / "data" / "samples" / sample), settings
    )


@pytest.fixture
def demo(tmp_path: Path) -> Any:
    return _run(tmp_path, "demo.json", "json")


def test_layer_has_the_fields_the_navigator_requires(demo: Any) -> None:
    layer = json.loads(AttackLayerWriter().write(demo))
    assert layer["domain"] == "enterprise-attack"
    assert layer["name"]
    assert layer["techniques"]
    for technique in layer["techniques"]:
        assert set(technique) <= TECHNIQUE_FIELDS, set(technique) - TECHNIQUE_FIELDS
        assert technique["techniqueID"].startswith("T")
    gradient = layer["gradient"]
    assert gradient["minValue"] == 0 and gradient["maxValue"] == 100 and gradient["colors"]


def test_each_score_is_the_highest_finding_behind_it(demo: Any) -> None:
    layer = json.loads(AttackLayerWriter().write(demo))
    scored = {t["techniqueID"]: t["score"] for t in layer["techniques"] if "score" in t}
    expected: dict[str, float] = {}
    for finding in demo.findings:
        for technique in techniques_for(finding.rule_id):
            best = expected.get(technique.technique_id, 0.0)
            expected[technique.technique_id] = max(best, round(finding.risk.score, 2))
    assert scored == expected


def test_sub_techniques_open_under_their_parent(demo: Any) -> None:
    layer = json.loads(AttackLayerWriter().write(demo))
    ids = {t["techniqueID"]: t for t in layer["techniques"]}
    for technique_id in ids:
        if "." in technique_id:
            assert ids[technique_id.split(".")[0]]["showSubtechniques"] is True


def test_the_layer_is_byte_for_byte_reproducible(tmp_path: Path) -> None:
    """NFR-1: two separate databases, same data and config, same file."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = AttackLayerWriter().write(_run(tmp_path / "a", "demo.json", "json"))
    second = AttackLayerWriter().write(_run(tmp_path / "b", "demo.json", "json"))
    assert first == second


def test_a_run_without_findings_gives_an_empty_layer(tmp_path: Path) -> None:
    sample = tmp_path / "quiet.csv"
    sample.write_text(
        "event_id,timestamp,source,asset_id,event_type,severity,actor\n"
        "Q1,2026-01-01T10:00:00Z,auth,LAB-01,login_success,1,u1\n",
        encoding="utf-8",
    )
    repository = SqliteAnalysisRepository(tmp_path / "q.db")
    repository.initialise()
    import yaml

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    result = AnalysisEngine(repository).run(source_for("csv", sample), settings)
    assert json.loads(AttackLayerWriter().write(result))["techniques"] == []


def test_the_format_is_registered_for_cli_and_api() -> None:
    from phantom_core.cli import _build_parser

    assert isinstance(writer_for("attack-layer"), AttackLayerWriter)
    args = _build_parser().parse_args(["analyze", "x.csv", "--report", "attack-layer"])
    assert args.report == "attack-layer"
