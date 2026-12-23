"""Every error of the API carries an `error_code` (FR-7.6), the framework's own too (AIL-046)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration


@pytest.fixture
def client(settings: dict[str, Any], database: Any) -> Any:
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(
        app, base_url="http://127.0.0.1", raise_server_exceptions=False
    ) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/nothing", 404, "NOT_FOUND"),
        ("DELETE", "/api/v1/runs", 405, "METHOD_NOT_ALLOWED"),
        ("GET", "/api/v1/runs?limit=x", 422, "VALIDATION_ERROR"),
        ("GET", "/api/v1/runs/diff", 422, "VALIDATION_ERROR"),
        ("GET", "/api/v1/audit?before=99999999999999999999", 422, "VALIDATION_ERROR"),
        # On PostgreSQL this looked like a database that is down.
        ("GET", "/api/v1/analyses/%00", 422, "VALIDATION_ERROR"),
        ("GET", "/api/v1/audit?action=%00", 422, "VALIDATION_ERROR"),
    ],
)
def test_the_framework_keeps_the_contract(
    client: Any, method: str, path: str, status: int, code: str
) -> None:
    answer = client.request(method, path)
    body = answer.json()
    assert (answer.status_code, body["error_code"]) == (status, code)
    assert set(body) == {"error_code", "message", "details"} and body["message"]


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"{", 422), (b"[" * 100_000, 400), (b"\xff", 400),
        (b'{"source": {"type": "csv", "path": "\\u0000"}}', 422),
        (b'{"source": {"type": "\\ud800", "path": "x"}}', 422),
        (b'{"source": {"type": "csv", "path": "\\ud800"}}', None),
    ],
)
def test_a_body_nobody_can_read(client: Any, body: bytes, status: int | None) -> None:
    answer = client.post(
        "/api/v1/analyses", content=body, headers={"content-type": "application/json"}
    )
    assert answer.json()["error_code"]
    assert answer.status_code == status if status else answer.status_code < 500


def test_what_was_sent_is_not_sent_back(client: Any) -> None:
    answer = client.post("/api/v1/analyses", json={"source": "x" * 1_000_000})
    assert answer.status_code == 422 and len(answer.content) < 1000
    assert answer.json()["details"]["problems"][0]["where"] == "body.source"


def test_an_unexpected_error_gives_no_reason_away(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("secret path /srv/x")

    monkeypatch.setattr(client.app.state.repository, "list_runs", broken)
    answer = client.get("/api/v1/runs")
    assert answer.status_code == 500 and answer.json()["error_code"] == "INTERNAL_ERROR"
    assert "secret" not in answer.text


def test_the_published_schema_names_the_real_error(client: Any) -> None:
    schema = client.get("/openapi.json").json()
    declared = schema["paths"]["/api/v1/runs"]["get"]["responses"]["422"]
    reference = declared["content"]["application/json"]["schema"]["$ref"]
    assert reference.endswith("/ErrorResponse")
