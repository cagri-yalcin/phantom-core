"""REST API: async submission, status, findings, reports and error mapping."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app

pytestmark = pytest.mark.integration

POLL_TIMEOUT_SECONDS = 15.0


@pytest.fixture
def client(settings: dict[str, Any], database: Path, tmp_path: Path) -> Any:
    from tests.conftest import SAMPLES

    app = create_app(settings, database, allowed_source_dirs=[SAMPLES, tmp_path])
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def _wait_for_completion(client: Any, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/analyses/{run_id}")
        if response.status_code == 200 and response.json()["status"] in ("completed", "failed"):
            return dict(response.json())
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish within {POLL_TIMEOUT_SECONDS}s")


def _start(client: Any, path: Path, source_type: str = "csv", **body: Any) -> str:
    response = client.post(
        "/api/v1/analyses",
        json={"source": {"type": source_type, "path": str(path)}, **body},
    )
    assert response.status_code == 202, response.text
    return str(response.json()["run_id"])


def test_health_reports_versions(client: Any) -> None:
    payload = client.get("/api/v1/health").json()
    assert payload["status"] == "ok"
    assert payload["schema_version"] >= 1
    assert payload["code_version"]


def test_submission_returns_immediately_with_a_run_id(client: Any, acceptance_csv: Path) -> None:
    """FR-8.1: the analysis must not block the request."""
    started = time.monotonic()
    run_id = _start(client, acceptance_csv)
    assert time.monotonic() - started < 2.0
    assert run_id


def test_analysis_completes_and_reports_contract_counts(
    client: Any, acceptance_csv: Path
) -> None:
    run_id = _start(client, acceptance_csv)
    payload = _wait_for_completion(client, run_id)
    assert payload["status"] == "completed"
    assert payload["counts"] == {"valid": 5, "duplicate": 1, "invalid": 1}


def test_findings_carry_evidence_and_justification(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)

    payload = client.get(f"/api/v1/analyses/{run_id}/findings").json()
    assert payload["count"] == 1
    finding = payload["findings"][0]
    assert finding["rule_id"] == "P-1"
    assert finding["evidence"] == ["E01", "E02", "E03"]
    assert 0 <= finding["score"] <= 100
    assert len(finding["contributions"]) == 8
    assert all(c["reason"] for c in finding["contributions"])


def test_findings_can_be_filtered_by_score(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    assert client.get(f"/api/v1/analyses/{run_id}/findings?min_score=99").json()["count"] == 0
    assert client.get(f"/api/v1/analyses/{run_id}/findings?min_score=10").json()["count"] == 1


def test_incidents_endpoint_exposes_the_graph_grouping(
    client: Any, acceptance_csv: Path
) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    payload = client.get(f"/api/v1/analyses/{run_id}/incidents").json()
    assert payload["count"] == 2
    first = payload["incidents"][0]
    assert first["event_ids"] == ["E01", "E02", "E03", "E04"]
    assert set(first["stages"]) == {"access", "recon_access"}


def test_json_report_contains_the_three_counts(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    summary = client.get(f"/api/v1/analyses/{run_id}/report?format=json").json()["summary"]
    assert summary["valid_events"] == 5
    assert summary["duplicate_records"] == 1
    assert summary["invalid_records"] == 1


def test_csv_report_is_served_as_csv(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    response = client.get(f"/api/v1/analyses/{run_id}/report?format=csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "finding_id" in response.text


def test_unknown_report_format_is_rejected_with_a_clear_code(
    client: Any, acceptance_csv: Path
) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    response = client.get(f"/api/v1/analyses/{run_id}/report?format=parquet")
    assert response.status_code == 415
    assert response.json()["error_code"] == "UNSUPPORTED_FORMAT"


def test_unknown_run_returns_a_structured_not_found(client: Any) -> None:
    response = client.get("/api/v1/analyses/run-does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error_code"] == "RUN_NOT_FOUND"
    assert "run-does-not-exist" in body["message"]


def test_missing_source_file_is_reported_as_unreadable_not_as_a_missing_run(
    client: Any, tmp_path: Path
) -> None:
    response = client.post(
        "/api/v1/analyses",
        json={"source": {"type": "csv", "path": str(tmp_path / "nope.csv")}},
    )
    assert response.status_code == 422
    assert response.json()["error_code"] == "SOURCE_UNREADABLE"


def test_malformed_request_body_is_a_validation_error(client: Any) -> None:
    response = client.post("/api/v1/analyses", json={"source": {"type": "parquet"}})
    assert response.status_code == 422


def test_config_override_changes_the_fingerprint(client: Any, acceptance_csv: Path) -> None:
    """US-08: a setting change must be visible, not silent."""
    baseline_run = _start(client, acceptance_csv)
    _wait_for_completion(client, baseline_run)
    overridden_run = _start(
        client, acceptance_csv, config_overrides={"correlation.window_seconds": 30}
    )
    _wait_for_completion(client, overridden_run)

    diff = client.get(f"/api/v1/runs/diff?a={baseline_run}&b={overridden_run}").json()
    assert "config_hash" in diff["fingerprint_differs_in"]
    # A 30-second window cannot hold three failures a minute apart.
    assert diff["removed"]


def test_identical_submission_resolves_to_the_same_run(
    client: Any, acceptance_csv: Path
) -> None:
    """AC-6 through the API: the queued id stays pollable via its alias."""
    first = _start(client, acceptance_csv)
    first_payload = _wait_for_completion(client, first)
    second = _start(client, acceptance_csv)
    second_payload = _wait_for_completion(client, second)

    assert first != second
    assert first_payload["run_id"] == second_payload["run_id"]
    assert first_payload["fingerprint"]["value"] == second_payload["fingerprint"]["value"]


def test_runs_listing_is_bounded(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    payload = client.get("/api/v1/runs?limit=5").json()
    assert 1 <= len(payload["runs"]) <= 5


def test_plugins_endpoint_lists_discovered_rules(client: Any) -> None:
    payload = client.get("/api/v1/plugins").json()
    ids = {p["plugin_id"] for p in payload["plugins"]}
    assert {"failed_login_threshold", "post_access_activity"} <= ids


def test_auth_log_can_be_analysed_through_the_api(client: Any) -> None:
    """The sshd adapter is reachable from the API, with its year/tz options."""
    from tests.conftest import SAMPLES

    run_id = _start(
        client, SAMPLES / "auth_rfc3164.log", source_type="sshd"
    )
    rejected = _wait_for_completion(client, run_id)
    assert rejected["counts"]["invalid"] == 5, "no year/tz: every line must be rejected"

    response = client.post(
        "/api/v1/analyses",
        json={"source": {"type": "sshd", "path": str(SAMPLES / "auth_rfc3164.log"),
                         "year": 2025, "tz": "+03:00"}},
    )
    accepted = _wait_for_completion(client, response.json()["run_id"])
    assert accepted["counts"]["valid"] == 5


def test_findings_carry_attack_labels(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    (finding,) = client.get(f"/api/v1/analyses/{run_id}/findings").json()["findings"]
    assert finding["attack"] == [
        {
            "technique_id": "T1110.001",
            "name": "Brute Force: Password Guessing",
            "tactic": "Credential Access",
        }
    ]


def test_report_as_an_attack_navigator_layer(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    layer = client.get(f"/api/v1/analyses/{run_id}/report?format=attack-layer").json()
    assert layer["domain"] == "enterprise-attack"
    assert [t["techniqueID"] for t in layer["techniques"]] == ["T1110", "T1110.001"]


def test_pdf_report_is_served_as_a_download(client: Any, acceptance_csv: Path) -> None:
    pytest.importorskip("reportlab")
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    response = client.get(f"/api/v1/analyses/{run_id}/report", params={"format": "pdf"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")



def test_explanation_endpoint_defaults_to_the_template(client: Any, acceptance_csv: Path) -> None:
    run_id = _start(client, acceptance_csv)
    _wait_for_completion(client, run_id)
    finding = client.get(f"/api/v1/analyses/{run_id}/findings").json()["findings"][0]
    url = f"/api/v1/analyses/{run_id}/findings/{finding['finding_id']}/explanation"
    body = client.get(url).json()
    assert body["source"] == "template" and body["verified"] is True
    assert f"{finding['score']:.2f}" in body["text"]
    missing = client.get(f"/api/v1/analyses/{run_id}/findings/nope/explanation")
    assert missing.status_code == 404


def test_a_remote_explain_endpoint_stops_the_server_from_starting(
    settings: dict[str, Any], database: Path
) -> None:
    from phantom_core.domain.errors import ConfigurationError

    remote = {**settings, "explain": {"enabled": True, "endpoint": "http://203.0.113.5:11434"}}
    with pytest.raises(ConfigurationError, match="on this machine"):
        create_app(remote, database)
