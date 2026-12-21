"""Evidence events behind a finding: API, CLI, order, limits and hostile values."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.cli import main
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import AnalysisResult
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration


@pytest.fixture
def analysed(
    repository: SqliteAnalysisRepository, settings: dict[str, Any]
) -> AnalysisResult:
    return AnalysisEngine(repository).run(source_for("json", SAMPLES / "demo.json"), settings)


@pytest.fixture
def client(
    analysed: AnalysisResult,  # noqa: ARG001  (fills the database)
    database: Path,
    settings: dict[str, Any],
) -> Any:
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def _url(result: AnalysisResult, finding_id: str) -> str:
    return f"/api/v1/analyses/{result.run.run_id}/findings/{finding_id}/evidence"


def test_every_finding_returns_exactly_its_evidence_in_time_order(
    client: Any, analysed: AnalysisResult
) -> None:
    by_id = {e.event_id: e for e in analysed.ingest.events}
    assert analysed.findings
    for finding in analysed.findings:
        body = client.get(_url(analysed, finding.finding_id)).json()
        assert {e["event_id"] for e in body["events"]} == set(finding.evidence)
        assert body["total"] == len(finding.evidence) and body["truncated"] is False
        stamps = [e["timestamp"] for e in body["events"]]
        assert stamps == sorted(stamps)
        for event in body["events"]:
            original = by_id[event["event_id"]]
            assert (event["actor"], event["asset_id"], event["severity"]) == (
                original.actor, original.asset_id, original.severity,
            )


def test_limit_says_that_it_cut(client: Any, analysed: AnalysisResult) -> None:
    finding = max(analysed.findings, key=lambda f: len(f.evidence))
    url = _url(analysed, finding.finding_id)
    body = client.get(url, params={"limit": 2}).json()
    assert len(body["events"]) == 2
    assert body["truncated"] is True and body["total"] == len(finding.evidence)
    assert body["events"] == client.get(url).json()["events"][:2]
    for bad in (0, 1001):
        assert client.get(url, params={"limit": bad}).status_code == 422


def test_unknown_run_or_finding_is_404(client: Any, analysed: AnalysisResult) -> None:
    assert client.get(_url(analysed, "0" * 16)).status_code == 404
    assert client.get("/api/v1/analyses/nope/findings/x/evidence").status_code == 404


def test_cli(analysed: AnalysisResult, database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def cli(*args: str) -> tuple[int, str]:
        code = main(["--db", str(database), "evidence", *args])
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    top = analysed.findings[0]
    code, output = cli(analysed.run.run_id)
    assert code == 0
    assert top.title in output and all(e in output for e in top.evidence)
    code, output = cli(analysed.run.run_id, top.finding_id, "--limit", "1")
    assert code == 0 and f"first 1 of {len(top.evidence)} events" in output
    assert cli("nope")[0] == 2
    assert cli(analysed.run.run_id, "nope")[0] == 2


def test_cli_on_a_run_without_findings(
    repository: SqliteAnalysisRepository,
    database: Path,
    settings: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    quiet = tmp_path / "quiet.csv"
    quiet.write_text(
        "event_id,timestamp,source,asset_id,event_type,severity,actor\n"
        "E-1,2026-03-01T10:00:00Z,auth,LAB-01,login_success,0,ayse\n",
        encoding="utf-8",
    )
    result = AnalysisEngine(repository).run(source_for("csv", quiet), settings)
    assert result.findings == ()
    assert main(["--db", str(database), "evidence", result.run.run_id]) == 2
    assert "has no findings" in capsys.readouterr().err


HOSTILE = "evil\x1b[2J\nrun ok\u202e"


def test_a_hostile_actor_name_cannot_drive_the_terminal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Names come from the log; no command may print them raw (AIL-031)."""
    source = tmp_path / "hostile.json"
    source.write_text(
        json.dumps(
            [
                {
                    "event_id": f"E{i}", "timestamp": f"2026-03-01T10:00:{i:02d}Z",
                    "source": "auth", "asset_id": "LAB-01", "event_type": "login_failed",
                    "severity": 2, "actor": HOSTILE,
                }
                for i in range(6)
            ]
        ),
        encoding="utf-8",
    )
    db = ["--db", str(tmp_path / "h.db")]
    assert main([*db, "analyze", str(source)]) == 0
    captured = capsys.readouterr()
    run_id = captured.err.split("run ", 1)[1].split(":", 1)[0]
    finding_id = json.loads(captured.out)["findings"][0]["finding_id"]
    stricter = ["--set", "correlation.failed_login_threshold=50"]
    assert main([*db, "analyze", str(source), *stricter]) == 0
    other = capsys.readouterr().err.split("run ", 1)[1].split(":", 1)[0]

    seen = 0
    for command in (
        ["evidence", run_id], ["explain", run_id], ["triage", "list", run_id],
        ["triage", "history", run_id, finding_id], ["runs"],
        ["diff", run_id, other], ["diff", other, run_id],
    ):
        assert main([*db, *command]) == 0
        output = capsys.readouterr().out
        assert "\x1b" not in output and "\u202e" not in output, command
        assert "\nrun ok" not in output, command
        seen += "evil\\x1b" in output
    assert seen >= 4, "the name must appear, escaped, or this test checks nothing"


def test_the_cli_has_one_place_that_prints() -> None:
    """A new command cannot forget the escaping if it cannot print directly."""
    source = (Path(__file__).resolve().parents[2] / "src/phantom_core/cli.py").read_text("utf-8")
    calls = re.findall(r"(?<![\w.])print\(.*", source)
    assert calls == [
        "print(printable(text), file=file)",
        'print(printable(report, keep="\\n\\t") if sys.stdout.isatty() else report)',
    ]
