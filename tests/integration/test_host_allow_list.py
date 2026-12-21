"""Host allow-list: the API refuses requests that name a foreign host.

The API has no authentication and listens on 127.0.0.1. That is not enough on
its own: a web page on another site can point its own DNS name at 127.0.0.1
(DNS rebinding) and then read the API as if it were same-origin. The browser
still sends the attacker's name in the Host header, which is what is checked.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app, host_without_port
from phantom_core.cli import _build_parser

pytestmark = pytest.mark.integration


@pytest.fixture
def client(settings: dict[str, Any], database: Path) -> Any:
    with TestClient(create_app(settings, database), base_url="http://127.0.0.1") as test_client:
        yield test_client


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "localhost", "[::1]:8000"])
def test_loopback_names_are_served(client: Any, host: str) -> None:
    assert client.get("/api/v1/health", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("path", ["/api/v1/health", "/api/v1/runs", "/dashboard"])
def test_a_rebound_foreign_name_is_refused_everywhere(client: Any, path: str) -> None:
    response = client.get(path, headers={"host": "attacker.example:8000"})
    assert response.status_code == 400
    body = response.json()
    assert body["error_code"] == "HOST_NOT_ALLOWED"
    assert "api.allowed_hosts" in body["message"]


def test_a_foreign_name_cannot_start_an_analysis(client: Any, acceptance_csv: Path) -> None:
    response = client.post(
        "/api/v1/analyses",
        json={"source": {"type": "csv", "path": str(acceptance_csv)}},
        headers={"host": "attacker.example"},
    )
    assert response.status_code == 400
    assert client.get("/api/v1/runs").json()["runs"] == []


def test_configured_names_extend_the_list(settings: dict[str, Any], database: Path) -> None:
    app = create_app(settings, database, allowed_hosts=["phantom.lab"])
    with TestClient(app, base_url="http://phantom.lab") as lab:
        assert lab.get("/api/v1/health").status_code == 200
        assert lab.get("/api/v1/health", headers={"host": "localhost"}).status_code == 400


def test_star_turns_the_check_off(settings: dict[str, Any], database: Path) -> None:
    with TestClient(create_app(settings, database, allowed_hosts=["*"])) as anything:
        assert anything.get("/api/v1/health", headers={"host": "x.example"}).status_code == 200


def test_the_shipped_config_lists_only_loopback(settings: dict[str, Any]) -> None:
    assert sorted(settings["api"]["allowed_hosts"]) == ["127.0.0.1", "::1", "localhost"]


@pytest.mark.parametrize(
    "header,expected",
    [("LOCALHOST:8000", "localhost"), ("[::1]:8000", "::1"), ("::1", "::1"), ("a.b", "a.b")],
)
def test_host_without_port(header: str, expected: str) -> None:
    assert host_without_port(header) == expected


def test_serve_accepts_extra_hosts() -> None:
    args = _build_parser().parse_args(["serve", "--allow-host", "a.lab", "--allow-host", "b"])
    assert args.allow_host == ["a.lab", "b"]


def test_compose_publishes_on_loopback_only() -> None:
    from tests.conftest import REPO_ROOT

    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert '"127.0.0.1:8000:8000"' in compose
    assert '- "8000:8000"' not in compose
