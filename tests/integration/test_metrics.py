"""`/metrics` and the monitoring files that read it (ADR-19)."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

from phantom_core import CODE_VERSION
from phantom_core.api.app import create_app
from phantom_core.api.auth import KeyStore, Role
from phantom_core.observability.metrics import Metrics
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration

MONITORING = Path(__file__).resolve().parents[2] / "deploy" / "monitoring"
STAGES = {"ingest", "correlate", "rules", "score", "save"}


@pytest.fixture
def client(settings: dict[str, Any], database: Path, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES, tmp_path])
    with TestClient(app, base_url="http://127.0.0.1") as running:
        yield running


def _samples(client: TestClient) -> dict[tuple[str, frozenset[tuple[str, str]]], float]:
    """Read the way Prometheus reads it; a malformed line raises here."""
    response = client.get("/metrics")
    assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
    return {
        (s.name, frozenset(s.labels.items())): s.value
        for family in text_string_to_metric_families(response.text)
        for s in family.samples
    }


def _value(client: TestClient, name: str, **labels: str) -> float:
    return _samples(client).get((name, frozenset(labels.items())), 0.0)


def _analyse(client: TestClient, path: str, kind: str = "csv") -> str:
    body = {"source": {"type": kind, "path": path}}
    run_id = str(client.post("/api/v1/analyses", json=body).json()["run_id"])
    for _ in range(200):
        status = client.get(f"/api/v1/analyses/{run_id}").json()["status"]
        if status in ("completed", "failed"):
            return str(status)
        time.sleep(0.05)
    raise AssertionError("the job never finished")


def test_an_analysis_shows_up_in_every_family(client: TestClient) -> None:
    assert _analyse(client, str(SAMPLES / "acceptance.csv")) == "completed"
    prefix = "phantom_core_"
    assert _value(client, f"{prefix}analysis_jobs_total", status="completed", error_code="") == 1
    # The seven rows of the guide: five valid, one duplicate, one invalid.
    for result, count in (("valid", 5), ("duplicate", 1), ("invalid", 1)):
        assert _value(client, f"{prefix}events_total", result=result) == count
    assert _value(client, f"{prefix}findings_total", rule="P-1", level="medium") == 1
    for stage in STAGES:
        name = f"{prefix}analysis_stage_duration_seconds_count"
        assert _value(client, name, stage=stage) == 1, stage
    assert _value(client, f"{prefix}analysis_duration_seconds_count") == 1
    assert _value(client, f"{prefix}build_info", version=CODE_VERSION) == 1
    assert _value(client, f"{prefix}database_up") == 1
    assert _value(client, f"{prefix}jobs_waiting") == 0
    assert _value(client, f"{prefix}jobs_running") == 0


def test_a_failed_job_is_counted_with_its_reason(client: TestClient, tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text('[{"event_id":', encoding="utf-8")
    assert _analyse(client, str(broken), "json") == "failed"
    failed = {
        labels: value
        for (name, labels), value in _samples(client).items()
        if name == "phantom_core_analysis_jobs_total"
    }
    [(labels, value)] = failed.items()
    assert value == 1
    assert dict(labels)["status"] == "failed"
    assert re.fullmatch(r"[A-Z_]+", dict(labels)["error_code"])


def test_nothing_from_the_event_file_becomes_a_label(client: TestClient) -> None:
    """Names of people and machines belong to whoever may read the results."""
    assert _analyse(client, str(SAMPLES / "demo.json"), "json") == "completed"
    text = client.get("/metrics").text
    events = json.loads((SAMPLES / "demo.json").read_text(encoding="utf-8"))
    names = {e["actor"] for e in events} | {e["asset_id"] for e in events}
    assert len(names) > 5
    assert [name for name in names if name in text] == []


def test_asking_for_strange_addresses_creates_no_new_series(client: TestClient) -> None:
    for i in range(30):
        client.get(f"/wp-admin/{i}")
        client.get(f"/api/v1/analyses/run-{i}")
        client.request(f"X{i}", "/")
    name = "phantom_core_http_requests_total"
    series = [dict(labels) for (n, labels) in _samples(client) if n == name]
    assert {s["route"] for s in series} <= {
        "unmatched", "/", "/metrics", "/api/v1/analyses/{run_id}"
    }
    assert {s["method"] for s in series} <= {"GET", "other"}
    assert _value(client, name, method="GET", route="unmatched", status="404") == 30


def test_with_keys_on_a_viewer_key_is_needed(settings: dict[str, Any], database: Path) -> None:
    app = create_app(settings, database, auth_enabled=True)
    _, key = KeyStore(database).create("prometheus", Role.VIEWER)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/metrics").status_code == 401
        answer = client.get("/metrics", headers={"Authorization": f"Bearer {key}"})
        assert answer.status_code == 200
        # The refusal itself is counted, which is how key guessing gets noticed.
        assert 'status="401"' in answer.text


def test_a_lost_database_is_reported_not_raised(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from phantom_core.domain.errors import StorageError

    def gone(_limit: int) -> None:
        raise StorageError("gone")

    monkeypatch.setattr(client.app.state.repository, "list_runs", gone)  # type: ignore[attr-defined]
    assert _value(client, "phantom_core_database_up") == 0


def test_histogram_edges_and_escaping() -> None:
    metrics = Metrics('v"1\\\n')
    for seconds in (0.0, 1.0, 1.0001, 500.0, float("nan"), -1.0):
        metrics.job_seconds.observe(seconds)
    families = {f.name: f for f in text_string_to_metric_families(metrics.render())}
    buckets = {
        s.labels["le"]: s.value
        for s in families["phantom_core_analysis_duration_seconds"].samples
        if s.name.endswith("_bucket")
    }
    assert buckets["0.01"] == 1
    assert buckets["1.0"] == 2, "a value on the edge belongs to that bucket"
    assert buckets["2.5"] == 3
    assert buckets["+Inf"] == 4, "nonsense values are not counted"
    assert families["phantom_core_build_info"].samples[0].labels["version"] == 'v"1\\\n'


def test_dashboard_and_alerts_only_use_metrics_that_exist(client: TestClient) -> None:
    """A renamed metric leaves an empty panel, and an alert that never fires."""
    _analyse(client, str(SAMPLES / "acceptance.csv"))
    exported = {name for name, _ in _samples(client)}
    dashboard = json.loads(
        (MONITORING / "grafana/dashboards/phantom-core.json").read_text(encoding="utf-8")
    )
    alerts = yaml.safe_load((MONITORING / "alerts.yml").read_text(encoding="utf-8"))
    queries = [t["expr"] for p in dashboard["panels"] for t in p["targets"]]
    queries += [r["expr"] for g in alerts["groups"] for r in g["rules"]]
    assert len(queries) > 15
    used = {name for q in queries for name in re.findall(r"phantom_core_\w+", q)}
    assert used - exported == set()
