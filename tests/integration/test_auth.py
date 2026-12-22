"""API keys and roles (ADR-13).

Each role test sends the same requests with keys of different roles and checks
the line is drawn where the docs say: viewer reads, analyst also starts
analyses, admin also sends config_overrides.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.api.auth import FailureLimiter, KeyStore, Role, is_public, parse_key
from phantom_core.cli import check_exposure, main
from phantom_core.domain.errors import ConfigurationError
from phantom_core.persist.database import open_database

pytestmark = pytest.mark.integration


@pytest.fixture
def keys(database: Path) -> dict[str, str]:
    store = KeyStore(database)
    return {role.value: store.create(f"{role.value}-user", role)[1] for role in Role}


@pytest.fixture
def client(settings: dict[str, Any], database: Path, keys: dict[str, str]) -> Any:
    from tests.conftest import SAMPLES

    assert keys  # created before the app opens the database

    app = create_app(settings, database, allowed_source_dirs=[SAMPLES], auth_enabled=True)
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def analysis(acceptance_csv: Path, **extra: Any) -> dict[str, Any]:
    return {"source": {"type": "csv", "path": str(acceptance_csv)}, **extra}


# --- who may do what ------------------------------------------------------------


def test_without_a_key_only_public_paths_answer(client: Any) -> None:
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/dashboard").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    response = client.get("/api/v1/runs")
    assert response.status_code == 401
    assert response.json()["error_code"] == "AUTH_REQUIRED"
    assert response.headers["www-authenticate"].startswith("Bearer")


def test_health_tells_the_panel_that_keys_are_needed(client: Any) -> None:
    assert client.get("/api/v1/health").json()["auth"] == "api_key"


@pytest.mark.parametrize("role", ["viewer", "analyst", "admin"])
def test_every_role_can_read(client: Any, keys: dict[str, str], role: str) -> None:
    assert client.get("/api/v1/runs", headers=bearer(keys[role])).status_code == 200
    assert client.get("/api/v1/sources", headers=bearer(keys[role])).status_code == 200


def test_viewer_cannot_start_an_analysis(
    client: Any, keys: dict[str, str], acceptance_csv: Path
) -> None:
    response = client.post(
        "/api/v1/analyses", json=analysis(acceptance_csv), headers=bearer(keys["viewer"])
    )
    assert response.status_code == 403
    assert response.json()["error_code"] == "ROLE_FORBIDDEN"
    assert "'analyst'" in response.json()["message"]


def test_analyst_can_start_but_not_override(
    client: Any, keys: dict[str, str], acceptance_csv: Path
) -> None:
    ok = client.post(
        "/api/v1/analyses", json=analysis(acceptance_csv), headers=bearer(keys["analyst"])
    )
    assert ok.status_code == 202
    overrides = {"config_overrides": {"correlation.failed_login_threshold": 2}}
    refused = client.post(
        "/api/v1/analyses",
        json=analysis(acceptance_csv, **overrides),
        headers=bearer(keys["analyst"]),
    )
    assert refused.status_code == 403
    assert "config_overrides needs the 'admin' role" in refused.json()["message"]


def test_admin_can_override_within_the_allowed_range(
    client: Any, keys: dict[str, str], acceptance_csv: Path
) -> None:
    good = {"config_overrides": {"correlation.failed_login_threshold": 2}}
    assert (
        client.post(
            "/api/v1/analyses", json=analysis(acceptance_csv, **good), headers=bearer(keys["admin"])
        ).status_code
        == 202
    )
    # Admin is not a bypass: the allow-list and ranges still apply.
    bad = {"config_overrides": {"correlation.failed_login_threshold": 0}}
    response = client.post(
        "/api/v1/analyses", json=analysis(acceptance_csv, **bad), headers=bearer(keys["admin"])
    )
    assert response.json()["error_code"] == "OVERRIDE_NOT_ALLOWED"


def test_x_api_key_header_works_too(client: Any, keys: dict[str, str]) -> None:
    response = client.get("/api/v1/whoami", headers={"X-API-Key": keys["analyst"]})
    assert response.json()["role"] == "analyst"
    assert response.json()["name"] == "analyst-user"


# --- bad keys ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    ["", "nonsense", "pck_", "pck_abc_", "pck_000000000000_wrongsecret", "Basic xyz"],
)
def test_malformed_or_unknown_keys_are_refused(client: Any, key: str) -> None:
    assert client.get("/api/v1/runs", headers=bearer(key)).status_code == 401


def test_right_id_wrong_secret_is_refused(client: Any, keys: dict[str, str]) -> None:
    key_id = keys["admin"].split("_")[1]
    assert client.get("/api/v1/runs", headers=bearer(f"pck_{key_id}_guess")).status_code == 401


def test_a_revoked_key_stops_working_immediately(
    client: Any, keys: dict[str, str], database: Path
) -> None:
    key = keys["viewer"]
    assert client.get("/api/v1/runs", headers=bearer(key)).status_code == 200
    assert KeyStore(database).revoke(key.split("_")[1]) is True
    assert client.get("/api/v1/runs", headers=bearer(key)).status_code == 401


def test_repeated_failures_from_one_client_are_throttled(client: Any, keys: dict[str, str]) -> None:
    for _ in range(10):
        client.get("/api/v1/runs", headers=bearer("pck_x_y"))
    response = client.get("/api/v1/runs", headers=bearer(keys["admin"]))
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_the_key_is_never_logged(
    client: Any, keys: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    secret = keys["viewer"].split("_", 2)[2]
    with caplog.at_level(logging.DEBUG):
        client.get("/api/v1/runs", headers=bearer(keys["viewer"] + "x"))
        client.post(
            "/api/v1/analyses",
            json={"source": {"type": "csv", "path": "x.csv"}},
            headers=bearer(keys["viewer"]),
        )
    text = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert "request refused" in text
    assert secret not in text


def test_only_a_hash_of_the_secret_is_stored(database: Path, keys: dict[str, str]) -> None:
    with open_database(database).connect() as connection:
        rows = connection.execute("SELECT * FROM api_keys").fetchall()
    stored = " ".join(str(value) for row in rows for value in tuple(dict(row).values()))
    for key in keys.values():
        assert key.split("_", 2)[2] not in stored
    assert rows
    assert all(len(row["secret_hash"]) == 64 for row in rows)
    if isinstance(database, Path):  # a file can be searched as a whole, too
        raw = database.read_bytes()
        assert not any(key.split("_", 2)[2].encode() in raw for key in keys.values())


# --- defaults and the serve guard ----------------------------------------------------


def test_auth_is_off_by_default_and_everything_works_as_before(
    settings: dict[str, Any], database: Path
) -> None:
    with TestClient(create_app(settings, database), base_url="http://127.0.0.1") as c:
        assert c.get("/api/v1/runs").status_code == 200
        assert c.get("/api/v1/health").json()["auth"] == "none"


@pytest.mark.parametrize(
    "host,auth,allow,refused",
    [
        ("127.0.0.1", False, False, False),
        ("localhost", False, False, False),
        ("0.0.0.0", True, False, False),
        ("0.0.0.0", False, True, False),
        ("0.0.0.0", False, False, True),
        ("192.168.1.20", False, False, True),
    ],
)
def test_serve_refuses_the_network_without_keys(
    host: str, auth: bool, allow: bool, refused: bool
) -> None:
    if refused:
        with pytest.raises(ConfigurationError, match="without API keys"):
            check_exposure(host, auth, allow)
    else:
        check_exposure(host, auth, allow)


def test_keys_cli_round_trip(database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(database), "keys", "create", "--name", "ci", "--role", "viewer"]) == 0
    out = capsys.readouterr().out
    key = next(line.split()[1] for line in out.splitlines() if line.startswith("key:"))
    key_id = key.split("_")[1]
    assert main(["--db", str(database), "keys", "list"]) == 0
    listed = capsys.readouterr().out
    assert key_id in listed and "active" in listed and key.split("_", 2)[2] not in listed
    assert main(["--db", str(database), "keys", "revoke", key_id]) == 0
    assert main(["--db", str(database), "keys", "revoke", key_id]) == 2  # EXIT_ERROR
    capsys.readouterr()


# --- pieces -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        ("pck_abc123_s3cr3t", ("abc123", "s3cr3t")),
        ("pck_abc123_with_underscores", ("abc123", "with_underscores")),
        ("xyz_abc_def", None),
        ("pck_a-b_c", None),
        ("pck_" + "a" * 40 + "_x", None),
    ],
)
def test_parse_key(value: str, expected: tuple[str, str] | None) -> None:
    assert parse_key(value) == expected


def test_failure_limiter_window_slides() -> None:
    limiter = FailureLimiter(max_failures=3, window_seconds=60)
    for t in (0.0, 1.0, 2.0):
        limiter.record_failure("a", now=t)
    assert limiter.blocked("a", now=3.0)
    assert not limiter.blocked("b", now=3.0)
    assert not limiter.blocked("a", now=62.5)


@pytest.mark.parametrize(
    "path,public",
    [
        ("/", True),
        ("/dashboard", True),
        ("/static/app.js", True),
        ("/api/v1/health", True),
        ("/api/v1/healthz", False),
        ("/api/v1/runs", False),
        ("/static", False),
        ("/dashboard/../api/v1/runs", False),
    ],
)
def test_public_paths_are_exact(path: str, public: bool) -> None:
    assert is_public(path) is public


def test_roles_are_ordered() -> None:
    assert Role.ADMIN.allows(Role.ANALYST) and Role.ANALYST.allows(Role.VIEWER)
    assert not Role.VIEWER.allows(Role.ANALYST)
