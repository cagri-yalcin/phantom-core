"""The audit log end to end: API, CLI and both databases (ADR-20)."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.api.auth import KeyStore, Role
from phantom_core.cli import main
from phantom_core.domain.audit import Anchor
from phantom_core.domain.errors import StorageError
from phantom_core.persist import AuditLog, open_audit_log, open_repository
from phantom_core.persist import audit as audit_module
from phantom_core.persist.database import open_database
from tests.conftest import REPO_ROOT, SAMPLES

pytestmark = pytest.mark.integration


@pytest.fixture
def keys(database: Any) -> dict[str, str]:
    store = KeyStore(database)
    return {role.value: store.create(f"{role.value}-user", role)[1] for role in Role}


@pytest.fixture
def client(settings: dict[str, Any], database: Any, keys: dict[str, str]) -> Any:  # noqa: ARG001
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES], auth_enabled=True)
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def start(client: Any, headers: dict[str, str], **extra: Any) -> Any:
    source = {"type": "csv", "path": str(SAMPLES / "acceptance.csv")}
    return client.post("/api/v1/analyses", json={"source": source, **extra}, headers=headers)


def wait_for(client: Any, run_id: str, headers: dict[str, str]) -> None:
    for _ in range(200):
        job = client.get(f"/api/v1/analyses/{run_id}", headers=headers).json()
        if job["status"] == "completed":
            return
    raise AssertionError("the analysis did not finish")


def test_every_change_names_who_did_it(client: Any, keys: dict[str, str]) -> None:
    analyst, admin = bearer(keys["analyst"]), bearer(keys["admin"])
    run_id = start(client, analyst).json()["run_id"]
    wait_for(client, run_id, analyst)
    base = f"/api/v1/analyses/{run_id}/findings"
    finding = client.get(base, headers=analyst).json()["findings"][0]["finding_id"]
    client.post(f"{base}/{finding}/decisions", json={"verdict": "confirmed"}, headers=analyst)

    entries = client.get("/api/v1/audit", headers=admin).json()["entries"]
    assert [e["action"] for e in entries] == [
        "finding.decided", "analysis.requested", "key.created", "key.created", "key.created",
    ]
    decided, requested = entries[:2]
    assert decided["target"] == finding and decided["detail"]["verdict"] == "confirmed"
    assert requested["target"] == run_id
    assert decided["actor"] == requested["actor"]
    assert decided["actor"].startswith("analyst-user (")

    check = client.get("/api/v1/audit/verify", headers=admin).json()
    assert check == {
        "intact": True, "entries": 5, "problem": None,
        "head": f"5:{entries[0]['digest']}",
    }


def test_refused_requests_are_recorded_and_no_secret_is(
    client: Any, database: Any, keys: dict[str, str]
) -> None:
    wrong = keys["admin"][:-4] + "xxxx"
    assert client.get("/api/v1/runs", headers=bearer(wrong)).status_code == 401
    assert start(client, bearer(keys["viewer"])).status_code == 403
    overrides = {"correlation.failed_login_threshold": 2}
    assert start(client, bearer(keys["analyst"]), config_overrides=overrides).status_code == 403

    refused = open_audit_log(database).entries(action="access.refused")
    reasons = [json.loads(e.detail)["reason"] for e in refused]
    assert reasons == ["config_overrides without admin", "role too low", "no valid key"]
    assert refused[2].actor == "unknown"
    assert json.loads(refused[2].detail)["key_id"] == keys["admin"].split("_")[1]
    assert refused[1].actor.startswith("viewer-user (")

    everything = " ".join(str(e) for e in open_audit_log(database).everything())
    for key in (*keys.values(), wrong):
        assert key.split("_", 2)[2] not in everything


@pytest.mark.parametrize("path", ["/api/v1/audit", "/api/v1/audit/verify"])
def test_only_an_admin_reads_it_and_the_attempt_is_recorded(
    client: Any, database: Any, keys: dict[str, str], path: str
) -> None:
    for role in ("viewer", "analyst"):
        response = client.get(path, headers=bearer(keys[role]))
        assert response.status_code == 403
        assert response.json()["error_code"] == "ROLE_FORBIDDEN"
    refused = open_audit_log(database).entries(action="access.refused")
    assert {e.target for e in refused} == {f"GET {path}"} and len(refused) == 2
    assert client.get(path).status_code == 401
    assert client.get(path, headers=bearer(keys["admin"])).status_code == 200


def test_a_path_with_a_nul_byte_leaves_an_entry(client: Any, database: Any) -> None:
    """PostgreSQL refuses NUL; the entry must not be lost because of it."""
    assert client.get("/api/v1/runs/%00%1b[2J").status_code == 401
    (entry,) = open_audit_log(database).entries(action="access.refused")
    assert entry.target == "GET /api/v1/runs/\\x00\\x1b[2J"


def test_a_flood_of_refusals_does_not_fill_the_log(
    client: Any, database: Any, keys: dict[str, str]
) -> None:
    for _ in range(80):
        assert start(client, bearer(keys["viewer"])).status_code == 403
    assert len(open_audit_log(database).entries(500, action="access.refused")) == 60


def test_paging_and_a_bad_anchor(client: Any, keys: dict[str, str]) -> None:
    admin = bearer(keys["admin"])
    page = client.get("/api/v1/audit?limit=2", headers=admin).json()["entries"]
    assert [e["seq"] for e in page] == [3, 2]
    rest = client.get("/api/v1/audit?limit=2&before=2", headers=admin).json()["entries"]
    assert [e["seq"] for e in rest] == [1]
    assert client.get("/api/v1/audit?limit=0", headers=admin).status_code == 422
    bad = client.get("/api/v1/audit/verify?anchor=nonsense", headers=admin)
    assert bad.status_code == 400 and bad.json()["error_code"] == "VALIDATION_ERROR"


def test_what_cannot_be_recorded_does_not_happen(
    client: Any, keys: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise StorageError("disk full")

    admin = bearer(keys["admin"])
    monkeypatch.setattr(AuditLog, "record", broken)
    assert start(client, admin).status_code == 503
    assert client.get("/api/v1/runs", headers=admin).json()["runs"] == []
    # A refused request stays refused even then.
    assert start(client, bearer(keys["viewer"])).status_code == 403


def test_a_key_and_its_entry_are_saved_together_or_not_at_all(
    database: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = KeyStore(database)

    def broken(*_: Any, **__: Any) -> None:
        raise StorageError("disk full")

    monkeypatch.setattr("phantom_core.api.auth.append", broken)
    with pytest.raises(StorageError):
        store.create("half", Role.ADMIN)
    assert store.list() == []


def test_revoking_is_recorded_once(database: Any) -> None:
    store = KeyStore(database)
    record, _ = store.create("ci", Role.VIEWER)
    assert store.revoke(record.key_id) and not store.revoke(record.key_id)
    actions = [e.action for e in open_audit_log(database).entries()]
    assert actions == ["key.revoked", "key.created"]


def test_writers_at_the_same_moment_make_one_chain(database: Any) -> None:
    log = open_audit_log(database)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: log.record(actor="t", action="a", target=str(i)), range(40)))
    check = log.verify()
    assert check.intact and check.entries == 40


def test_a_changed_row_shows_in_the_cli(
    database: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = open_audit_log(database)
    for i in range(4):
        log.record(actor="ayla", action="finding.decided", target=f"F-{i}")
    head = log.verify().head
    db = ["--db", str(database)]
    assert main([*db, "audit", "verify"]) == 0
    assert f"head: {head}" in capsys.readouterr().out

    export = tmp_path / "audit.jsonl"
    assert main([*db, "audit", "export", "--out", str(export)]) == 0
    assert main(["audit", "verify", "--file", str(export), "--anchor", str(head)]) == 0

    with open_database(database).transaction() as connection:
        connection.execute("UPDATE audit_log SET actor = ? WHERE seq = ?", ("bora", 2))
    capsys.readouterr()
    assert main([*db, "audit", "verify"]) == 1
    assert "CHANGED: entry 2 was changed" in capsys.readouterr().err


def test_a_cut_log_shows_with_the_anchor(
    database: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    log = open_audit_log(database)
    for i in range(4):
        log.record(actor="ayla", action="finding.decided", target=f"F-{i}")
    head = log.verify().head
    with open_database(database).transaction() as connection:
        connection.execute("DELETE FROM audit_log WHERE seq > ?", (2,))
    db = ["--db", str(database)]
    assert main([*db, "audit", "verify"]) == 0
    assert main([*db, "audit", "verify", "--anchor", str(head)]) == 1
    assert "before entry 4 of the anchor" in capsys.readouterr().err
    assert main([*db, "audit", "verify", "--anchor", "4:xyz"]) == 2


def test_the_cli_records_its_own_actions(
    database: Any, acceptance_csv: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = ["--db", str(database)]
    main([*db, "analyze", str(acceptance_csv), "--set", "correlation.failed_login_threshold=4"])
    capsys.readouterr()
    assert main([*db, "audit", "list"]) == 0
    line = capsys.readouterr().out
    assert "analysis.requested" in line and "acceptance.csv" in line
    assert "failed_login_threshold" in line


def test_every_new_head_goes_to_the_service_log(database: Any) -> None:
    seen: list[str] = []

    class Catch(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.anchor)  # type: ignore[attr-defined]

    logger = logging.getLogger("phantom_core.audit")
    handler = Catch()
    logger.addHandler(handler)
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        log = open_audit_log(database)
        log.record(actor="a", action="b", target="c")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    (anchor,) = seen
    assert log.verify(Anchor.parse(anchor)).intact


def test_nothing_in_the_code_changes_or_removes_an_entry() -> None:
    for file in (REPO_ROOT / "src").rglob("*.py"):
        text = file.read_text(encoding="utf-8").upper()
        assert "UPDATE AUDIT_LOG" not in text and "DELETE FROM AUDIT_LOG" not in text, file


def test_an_older_database_gets_the_table(database: Any) -> None:
    repo = open_repository(database)
    repo.initialise()
    with open_database(database).transaction() as connection:
        connection.execute("DROP TABLE audit_log")
    open_repository(database).initialise()
    assert open_audit_log(database).verify().entries == 0
    assert audit_module.AUDIT_SCHEMA.count("CREATE TABLE IF NOT EXISTS") == 1
