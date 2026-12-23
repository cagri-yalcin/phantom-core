"""Rules from the configuration through the engine, the CLI and the API (ADR-21)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.cli import main
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import ConfigurationError
from phantom_core.ingest.readers import source_for
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration

RULE = {
    "id": "C-7", "title": "A failed login", "where": {"event_type": "login_failed"},
    "at_least": 2,
}


@pytest.fixture
def config(settings: dict[str, Any], tmp_path: Path) -> Path:
    settings["custom_rules"] = [RULE]
    settings["risk"]["rule_priors"]["C-7"] = 12
    path = tmp_path / "own.yaml"
    path.write_text(yaml.safe_dump(settings), encoding="utf-8")
    return path


def test_a_rule_is_scored_stored_and_part_of_the_fingerprint(
    settings: dict[str, Any], repository: Any, acceptance_csv: Path
) -> None:
    source = source_for("csv", acceptance_csv)
    before = AnalysisEngine(repository).run(source, settings)
    settings["custom_rules"] = [RULE]
    settings["risk"]["rule_priors"]["C-7"] = 12
    after = AnalysisEngine(repository).run(source, settings)

    assert after.run.fingerprint.value != before.run.fingerprint.value
    (found,) = [f for f in after.findings if f.rule_id == "C-7"]
    assert found.risk is not None
    prior = next(c for c in found.risk.contributions if c.name == "rule_prior")
    assert prior.value == 12
    # The other findings do not move by a hair.
    def others(result: Any) -> list[Any]:
        return [(f.finding_id, f.risk) for f in result.findings if f.rule_id != "C-7"]

    assert others(after) == others(before)
    stored = [f for f in repository.get_findings(after.run.run_id) if f.rule_id == "C-7"]
    assert [f.title for f in stored] == [found.title]
    assert "custom_rules:C-7" in {p.plugin for p in after.plugin_runs}


def test_rules_check(
    config: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(config), "rules", "check", str(acceptance_csv)]) == 0
    out = capsys.readouterr().out
    assert "3 of 5 events count, 1 finding(s)" in out and "no prior" not in out
    assert main(["--config", str(config), "plugins"]) == 0
    assert "custom_rules:C-7" in capsys.readouterr().out
    assert main(["rules", "check"]) == 0
    assert "holds no custom_rules" in capsys.readouterr().out


def test_a_mistake_stops_every_command_with_the_reason(
    config: Path, tmp_path: Path, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config.write_text(config.read_text().replace("login_failed\n  title", "login_fail\n  title")
                      .replace("event_type: login_failed", "event_type: login_fail"))
    db = ["--config", str(config), "--db", str(tmp_path / "d.db")]
    for command in (["rules", "check"], ["analyze", str(acceptance_csv)]):
        assert main([*db, *command]) == 2
        assert "can never match" in capsys.readouterr().err


def test_a_file_without_events_proves_nothing(
    config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "e.json"
    empty.write_text('{"x": 1}\n')
    assert main(["--config", str(config), "rules", "check", str(empty)]) == 2
    assert "no readable event" in capsys.readouterr().err


def test_the_api_lists_them_and_refuses_new_ones(
    settings: dict[str, Any], database: Any
) -> None:
    settings["custom_rules"] = [RULE]
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(app, base_url="http://127.0.0.1") as client:
        listed = client.get("/api/v1/plugins").json()["plugins"]
        assert listed[-1]["rule_ids"] == ["C-7"] and listed[-1]["title"] == "A failed login"
        # A caller must not bring its own rules: they decide what a finding is.
        body = {
            "source": {"type": "csv", "path": str(SAMPLES / "acceptance.csv")},
            "config_overrides": {"custom_rules": [RULE]},
        }
        answer = client.post("/api/v1/analyses", content=json.dumps(body))
        assert answer.status_code in (400, 422)


def test_a_mistake_stops_the_server_from_starting(
    settings: dict[str, Any], database: Any
) -> None:
    settings["custom_rules"] = [{**RULE, "id": "P-1"}]
    with pytest.raises(ConfigurationError, match="P- belongs"):
        create_app(settings, database)
