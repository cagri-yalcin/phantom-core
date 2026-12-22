"""Two databases, one behaviour (ADR-18).

The shared tests run on both when PHANTOM_TEST_POSTGRES is set. This file holds
what only a comparison, or only one of the two, can show.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from phantom_core.cli import main
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import ConfigurationError, StorageError
from phantom_core.domain.models import Verdict
from phantom_core.ingest.readers import source_for
from phantom_core.persist import open_repository, repository
from phantom_core.persist.database import (
    PostgresDatabase,
    SqliteDatabase,
    database_target,
    open_database,
    to_postgres_schema,
    without_password,
)
from phantom_core.report.writers import writer_for
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration

START = datetime(2026, 4, 1, 9, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ choosing one


def test_the_target_is_command_line_then_environment_then_config() -> None:
    config = {"storage": {"database_url": "sqlite:///from-config.db"}}
    assert database_target("cli.db", "env.db", config) == "cli.db"
    assert database_target(None, "env.db", config) == "env.db"
    assert database_target(None, None, config) == "sqlite:///from-config.db"
    assert database_target(None, None, {}) == "phantom_core.db"


def test_environment_and_config_really_reach_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, acceptance_csv: Path
) -> None:
    """Both were documented for several versions and read by nothing."""
    out = ["--out", str(tmp_path / "r.json")]
    monkeypatch.setenv("PHANTOM_CORE_DB", str(tmp_path / "env.db"))
    assert main(["analyze", str(acceptance_csv), *out]) == 0
    assert (tmp_path / "env.db").exists()

    monkeypatch.delenv("PHANTOM_CORE_DB")
    text = Path("config/default.yaml").read_text(encoding="utf-8")
    target = (tmp_path / "config.db").as_posix()
    changed = tmp_path / "c.yaml"
    changed.write_text(
        text.replace("sqlite:///phantom_core.db", f"sqlite:///{target}"), encoding="utf-8"
    )
    assert main(["--config", str(changed), "analyze", str(acceptance_csv), *out]) == 0
    assert (tmp_path / "config.db").exists()


@pytest.mark.parametrize(
    ("target", "path"),
    [("a.db", "a.db"), ("sqlite:///a.db", "a.db"), ("sqlite:////var/a.db", "/var/a.db")],
)
def test_file_targets(target: str, path: str) -> None:
    database = open_database(target)
    assert isinstance(database, SqliteDatabase)
    assert database.label == path


@pytest.mark.parametrize("target", ["mysql://host/db", "sqlite:///"])
def test_unusable_targets_are_refused(target: str) -> None:
    with pytest.raises(ConfigurationError):
        open_database(target)


def test_a_password_is_never_printed(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        without_password("postgresql://ana:s3cr%40t@db:5432/x?password=s3cr%40t")
        == "postgresql://ana@db:5432/x"
    )
    pytest.importorskip("psycopg")
    code = main(["--db", "postgresql://ana:s3cr%40t@127.0.0.1:1/x", "runs"])
    printed = "".join(capsys.readouterr())
    assert code != 0
    assert "STORAGE" in printed or "cannot open database" in printed
    assert "s3cr" not in printed


# -------------------------------------------------------------- the shared SQL


def test_the_schema_is_translated_completely() -> None:
    translated = to_postgres_schema(repository._SCHEMA)
    code = "\n".join(line.split("--")[0] for line in translated.splitlines())
    assert " REAL" not in code
    assert "AUTOINCREMENT" not in code
    assert code.count(" TEXT") == code.count(' TEXT COLLATE "C"')


def test_shared_sql_has_no_percent_sign() -> None:
    """PostgreSQL's driver would read one as a placeholder."""
    for module in ("persist/repository.py", "api/auth.py"):
        source = (Path("src/phantom_core") / module).read_text(encoding="utf-8")
        assert "%" not in source, module


# ------------------------------------------------------------------ PostgreSQL


def _names_that_sort_differently(tmp_path: Path) -> Path:
    """Same second, so only the id decides the order; Turkish puts ç before d and z."""
    rows = []
    for name in ["ıtır", "ilk", "çınar", "cem", "Zeki", "zeki", "İnci", "öykü"]:
        for k in range(3):
            stamp = START + timedelta(seconds=k * 20)
            rows.append(
                {
                    "event_id": f"{name}-{k}",
                    "timestamp": stamp.isoformat(),
                    "source": "auth",
                    "asset_id": "SRV-1",
                    "event_type": "login_failed",
                    "severity": 1,
                    "actor": name,
                }
            )
    path = tmp_path / "names.json"
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return path


def _stored(target: Path | str, source: Path, kind: str, settings: dict[str, Any]) -> Any:
    store = open_repository(target)
    store.initialise()
    result = AnalysisEngine(store).run(source_for(kind, source), settings)
    first = store.get_findings(result.run.run_id)[0]
    store.add_decision(
        result.run.run_id, first.finding_id, Verdict.CONFIRMED,
        note="ğüşiöç", decided_by="t", decided_at=START,
    )
    [decision] = store.decision_history(result.run.run_id, first.finding_id)
    return {
        "findings": store.get_findings(result.run.run_id),
        "events": store.get_events(result.run.run_id),
        "incidents": store.get_incidents(result.run.run_id),
        "ingest": store.get_ingest_summary(result.run.run_id),
        "digest": decision.evidence_digest,
        "note": decision.note,
        "fingerprint": result.run.fingerprint,
        "csv": writer_for("csv").write(result).replace(result.run.run_id, "RUN"),
        "summary": store.triage_summary(),
    }


@pytest.mark.postgres
@pytest.mark.parametrize("case", ["names", "demo", "acceptance"])
def test_both_databases_return_the_same_thing(
    case: str, postgres_url: str, sqlite_database: Path, tmp_path: Path, settings: dict[str, Any]
) -> None:
    source, kind = {
        "names": (_names_that_sort_differently(tmp_path), "json"),
        "demo": (SAMPLES / "demo.json", "json"),
        "acceptance": (SAMPLES / "acceptance.csv", "csv"),
    }[case]
    ours = _stored(sqlite_database, source, kind, settings)
    theirs = _stored(postgres_url, source, kind, settings)
    for name, value in ours.items():
        assert theirs[name] == value, name


def test_identical_analyses_started_together_share_one_run(
    database: Path | str, settings: dict[str, Any]
) -> None:
    """The slower one used to fail on the unique fingerprint (AIL-038)."""
    open_repository(database).initialise()
    errors: list[BaseException] = []
    gate = threading.Barrier(4)

    def analyse() -> None:
        try:
            store = open_repository(database)
            gate.wait()
            for _ in range(5):
                AnalysisEngine(store).run(source_for("json", SAMPLES / "demo.json"), settings)
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=analyse) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    store = open_repository(database)
    [run] = store.list_runs()
    assert run.valid_count == len(store.get_events(run.run_id))


@pytest.mark.postgres
def test_several_processes_may_start_on_an_empty_server(postgres_url: str) -> None:
    errors: list[BaseException] = []
    gate = threading.Barrier(6)

    def start() -> None:
        try:
            gate.wait()
            open_repository(postgres_url).initialise()
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=start) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with open_database(postgres_url).connect() as connection:
        rows = connection.execute("SELECT version FROM schema_version").fetchall()
    assert len(rows) == 1


@pytest.mark.postgres
def test_text_postgres_cannot_hold_is_a_storage_error_and_leaves_nothing(
    postgres_url: str, tmp_path: Path, settings: dict[str, Any]
) -> None:
    """PostgreSQL has no NUL character in text; SQLite does."""
    row = {
        "event_id": "a", "timestamp": START.isoformat(), "source": "auth", "asset_id": "S",
        "event_type": "login_failed", "severity": 1, "actor": "x\x00y",
    }
    path = tmp_path / "nul.json"
    path.write_text(json.dumps([row]), encoding="utf-8")
    store = open_repository(postgres_url)
    store.initialise()
    with pytest.raises(StorageError):
        AnalysisEngine(store).run(source_for("json", path), settings)
    assert all(store.get_events(run.run_id) == () for run in store.list_runs())


@pytest.mark.postgres
def test_postgres_is_what_a_postgres_url_opens(postgres_url: str) -> None:
    assert isinstance(open_database(postgres_url), PostgresDatabase)
