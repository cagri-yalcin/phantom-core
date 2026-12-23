"""Keeping the stored data: checked, copied, pruned, and refused if too new (ADR-22)."""

from __future__ import annotations

import os
import sqlite3
import stat
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from phantom_core.api.auth import KeyStore
from phantom_core.cli import main
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import StorageError
from phantom_core.domain.models import RunStatus, Verdict
from phantom_core.ingest.readers import source_for
from phantom_core.persist import SqlAnalysisRepository, open_audit_log, open_repository
from phantom_core.persist.database import SCHEMA_VERSION, SqliteDatabase, open_database
from tests.conftest import POSTGRES, SAMPLES

pytestmark = pytest.mark.integration


def analyse(target: Path | str, settings: dict, name: str = "demo.json") -> str:
    source = source_for(name.rpartition(".")[2], SAMPLES / name)
    return AnalysisEngine(open_repository(target)).run(source, settings).run.run_id


def date_back(target: Path | str, run_id: str, days: int) -> None:
    when = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with open_database(target).transaction() as connection:
        connection.execute("UPDATE runs SET created_at = ? WHERE run_id = ?", (when, run_id))


# ------------------------------------------------------------------- a newer schema


def test_a_database_of_a_newer_program_is_left_alone(
    database: Path | str, repository: SqlAnalysisRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    with open_database(database).transaction() as connection:
        connection.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION + 1,))
    for opening in (repository.initialise, lambda: KeyStore(database),
                    lambda: open_audit_log(database)):  # fmt: skip
        with pytest.raises(StorageError, match="newer phantom-core"):
            opening()
    assert main(["--db", str(database), "analyze", str(SAMPLES / "acceptance.csv")]) == 2
    assert "nothing was changed" in capsys.readouterr().err


# ------------------------------------------------------------------ delete and prune


def test_deleting_a_run_leaves_the_others_and_the_decisions(
    database: Path | str, repository: SqlAnalysisRepository, settings: dict
) -> None:
    old, new = analyse(database, settings), analyse(database, settings, "acceptance.csv")
    repository.add_run_alias("queued-1", old)
    repository.create_job("queued-1", "2026-01-01T00:00:00+00:00")
    finding = repository.get_findings(old)[0]
    repository.add_decision(
        old, finding.finding_id, Verdict.CONFIRMED, note="", decided_by="t",
        decided_at=datetime.now(timezone.utc),
    )
    kept = repository.get_findings(new)

    assert main(["--db", str(database), "runs", "delete", old]) == 0
    assert [r.run_id for r in repository.list_runs()] == [new]
    assert repository.get_findings(new) == kept
    assert repository.get_job("queued-1") is None and repository.get_run("queued-1") is None
    assert [t.confirmed for t in repository.triage_summary()] == [1]
    with open_database(database).connect() as connection:
        for table in ("events", "findings", "finding_evidence", "contributions", "incidents",
                      "plugin_runs", "rejected_records", "duplicate_records"):  # fmt: skip
            rows = connection.execute(f"SELECT DISTINCT run_id FROM {table}").fetchall()
            assert {r["run_id"] for r in rows} <= {new}, table
    entry = open_audit_log(database).entries(1, action="run.deleted")[0]
    assert entry.target == old and "asked for by id" in entry.detail
    assert main(["--db", str(database), "db", "check"]) == 0

    # The same analysis again finds the same thing, and the decision fits it again.
    again = analyse(database, settings)
    assert repository.current_decisions(again)[finding.finding_id].verdict is Verdict.CONFIRMED


def test_an_unknown_id_deletes_nothing(
    database: Path | str, repository: SqlAnalysisRepository, settings: dict,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    run_id = analyse(database, settings)
    assert main(["--db", str(database), "runs", "delete", run_id, "run-nope"]) == 2
    assert "nothing was deleted" in capsys.readouterr().err
    assert len(repository.list_runs()) == 1
    assert open_audit_log(database).verify().entries == 0


def test_prune_by_age_and_by_number(
    database: Path | str, repository: SqlAnalysisRepository, settings: dict,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    ids = []
    for days, window in ((100, 300), (50, 400), (10, 500), (200, 600)):
        settings["correlation"]["window_seconds"] = window
        ids.append(analyse(database, settings))
        date_back(database, ids[-1], days)
    repository.update_run_status(ids[3], RunStatus.RUNNING)  # old, but still at work

    def left() -> list[str]:
        return [r.run_id for r in repository.list_runs()]

    cli = ["--db", str(database), "runs", "prune"]
    assert main(cli) == 2  # without a rule everything would go
    assert main([*cli, "--keep", "-1"]) == 2
    assert main([*cli, "--older-than", "30", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert ids[0] in out and ids[1] in out and ids[2] not in out and ids[3] not in out
    assert len(left()) == 4
    assert main([*cli, "--older-than", "30", "--keep", "2"]) == 0
    assert left() == [ids[2], ids[1], ids[3]]
    assert main([*cli, "--keep", "1"]) == 0
    assert left() == [ids[2], ids[3]]
    assert "prune --keep 1" in open_audit_log(database).entries(1)[0].detail


@pytest.mark.skipif(bool(POSTGRES), reason="looks into the file")
def test_what_was_deleted_is_not_in_the_file_any_more(
    sqlite_database: Path, settings: dict, tmp_path: Path
) -> None:
    text = (SAMPLES / "acceptance.csv").read_text(encoding="utf-8")
    (tmp_path / "in.csv").write_text(text.replace("u1", "somebody-special"), encoding="utf-8")
    repository = open_repository(sqlite_database)
    run = AnalysisEngine(repository)
    repository.initialise()
    run_id = run.run(source_for("csv", tmp_path / "in.csv"), settings).run.run_id
    assert b"somebody-special" in sqlite_database.read_bytes()
    assert main(["--db", str(sqlite_database), "runs", "delete", run_id]) == 0
    assert b"somebody-special" not in sqlite_database.read_bytes()


# ---------------------------------------------------------------------------- check


@pytest.mark.usefixtures("repository")
@pytest.mark.parametrize(("sql", "says"), [
    ("DELETE FROM events WHERE event_id = 'SP01'", "events and holds"),
    ("DELETE FROM events WHERE event_id = 'SP01'", "names event SP01, which is not stored"),
    ("DELETE FROM finding_evidence", "has no evidence"),
    ("DELETE FROM findings", "does not exist"),
    ("UPDATE audit_log SET actor = 'nobody'", "entry 1 was changed"),
])  # fmt: skip
def test_check_finds_what_cannot_be_true(
    database: Path | str, capsys: pytest.CaptureFixture[str], sql: str, says: str
) -> None:
    assert main(["--db", str(database), "analyze", str(SAMPLES / "demo.json"),
                 "--fail-on", "critical"]) in (0, 1)  # fmt: skip
    assert main(["--db", str(database), "db", "check"]) == 0
    assert "no problem found" in capsys.readouterr().out
    with open_database(database).transaction() as connection:
        connection.execute(sql)
    assert main(["--db", str(database), "db", "check"]) == 1
    assert says in capsys.readouterr().err


def test_check_mentions_what_never_finished(
    database: Path | str, repository: SqlAnalysisRepository, settings: dict,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    repository.update_run_status(analyse(database, settings), RunStatus.RUNNING)
    assert main(["--db", str(database), "db", "check"]) == 0
    assert "1 not finished" in capsys.readouterr().out


def test_a_missing_or_foreign_file_is_no_healthy_database(tmp_path: Path) -> None:
    gone = tmp_path / "gone.db"
    for command in (["db", "check"], ["db", "backup", str(tmp_path / "b.db")],
                    ["runs", "prune", "--keep", "1"]):  # fmt: skip
        assert main(["--db", str(gone), *command]) == 2
        assert not gone.exists() and not (tmp_path / "b.db").exists()
    gone.write_text("not a database, but long enough to look at" * 40, encoding="utf-8")
    assert main(["--db", str(gone), "db", "check"]) == 2


def test_check_sees_damaged_pages(sqlite_database: Path, settings: dict) -> None:
    open_repository(sqlite_database).initialise()
    for window in range(300, 800, 100):
        settings["correlation"]["window_seconds"] = window
        analyse(sqlite_database, settings)
    data = bytearray(sqlite_database.read_bytes())
    middle = len(data) // 2 // 4096 * 4096
    data[middle : middle + 4096] = b"\xff" * 4096
    sqlite_database.write_bytes(data)
    assert main(["--db", str(sqlite_database), "db", "check"]) in (1, 2)


# --------------------------------------------------------------------------- backup


def test_a_backup_taken_during_writes_is_whole(
    sqlite_database: Path, settings: dict, tmp_path: Path
) -> None:
    repository = open_repository(sqlite_database)
    repository.initialise()
    analyse(sqlite_database, settings)
    stop = threading.Event()

    def write() -> None:
        window = 300
        while not stop.is_set():
            window += 1
            settings["correlation"]["window_seconds"] = window
            analyse(sqlite_database, settings)

    writer = threading.Thread(target=write)
    writer.start()
    try:
        for number in range(5):
            copy = tmp_path / f"copy{number}.db"
            assert main(["--db", str(sqlite_database), "db", "backup", str(copy)]) == 0
            assert main(["--db", str(copy), "db", "check"]) == 0
            assert open_repository(copy).list_runs()
    finally:
        stop.set()
        writer.join()
    assert not list(tmp_path.glob("*.partial*"))
    if os.name == "posix":
        assert stat.S_IMODE(copy.stat().st_mode) == 0o600
    assert len(open_audit_log(sqlite_database).entries(50, action="database.copied")) == 5


def test_a_backup_never_replaces_a_file_and_never_keeps_a_bad_copy(
    sqlite_database: Path, settings: dict, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    open_repository(sqlite_database).initialise()
    analyse(sqlite_database, settings)
    target = tmp_path / "copy.db"
    target.write_text("important", encoding="utf-8")
    assert main(["--db", str(sqlite_database), "db", "backup", str(target)]) == 2
    assert target.read_text(encoding="utf-8") == "important"

    with SqliteDatabase(sqlite_database).transaction() as connection:
        connection.execute("DELETE FROM finding_evidence")
    other = tmp_path / "other.db"
    assert main(["--db", str(sqlite_database), "db", "backup", str(other)]) == 2
    assert "not sound" in capsys.readouterr().err
    assert not other.exists() and not list(tmp_path.glob("*.partial*"))


def test_postgresql_is_sent_to_its_own_tool(
    postgres_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--db", postgres_url, "db", "backup", str(tmp_path / "x")]) == 2
    err = capsys.readouterr().err
    assert "pg_dump" in err and "local-test" not in err
    assert not list(tmp_path.iterdir())


def test_a_copy_is_an_ordinary_database(sqlite_database: Path, tmp_path: Path) -> None:
    open_repository(sqlite_database).initialise()
    copy = tmp_path / "copy.db"
    SqliteDatabase(sqlite_database).backup(copy)
    with sqlite3.connect(copy) as connection:
        assert connection.execute("SELECT version FROM schema_version").fetchone() == (1,)
