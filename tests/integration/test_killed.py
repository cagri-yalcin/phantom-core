"""The program is killed (SIGKILL, as by a power cut) before every single SQL statement.

A child process does one piece of work and kills itself before statement 1; the
next child before statement 2; and so on until one gets through. After each death
the database is opened again and has to tell the truth: either the work is there
completely, or it is not there. Nothing half done may look finished, and a
finished result may not be spoiled by a repetition that died.
"""

from __future__ import annotations

import os
import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from phantom_core.api.auth import KeyStore, Role
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.models import RunStatus, Verdict
from phantom_core.ingest.readers import source_for
from phantom_core.persist import SqlAnalysisRepository, open_audit_log, open_repository
from phantom_core.persist.database import PostgresDatabase, SqliteDatabase
from tests.conftest import REPO_ROOT, SAMPLES

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork and SIGKILL"),
]

DEMO = SAMPLES / "demo.json"
#: More statements than any of the works below needs.
ENOUGH = 2000


class _Deadly:
    """Passes statements on, and kills the process before number ``at``."""

    def __init__(self, connection: Any, countdown: list[int]) -> None:
        self._connection = connection
        self._countdown = countdown

    def _tick(self) -> None:
        self._countdown[0] -= 1
        if self._countdown[0] == 0:
            os.kill(os.getpid(), signal.SIGKILL)

    def execute(self, *arguments: Any) -> Any:
        self._tick()
        return self._connection.execute(*arguments)

    def executemany(self, *arguments: Any) -> Any:
        self._tick()
        return self._connection.executemany(*arguments)


def _die_at(at: int) -> None:
    """In the child only: every connection counts down, also right before a commit."""
    countdown = [at]
    for database in (SqliteDatabase, PostgresDatabase):
        for name in ("connect", "transaction"):
            original = getattr(database, name)

            @contextmanager
            def deadly(self: Any, original: Any = original) -> Iterator[Any]:
                with original(self) as connection:
                    wrapped = _Deadly(connection, countdown)
                    yield wrapped
                    wrapped._tick()

            setattr(database, name, deadly)


def survivors(work: Callable[[], object], after_death: Callable[[int], None]) -> int:
    """Returns how often the work was killed before it got through."""
    for at in range(1, ENOUGH):
        child = os.fork()
        if child == 0:  # pragma: no cover - this process never reports coverage
            try:
                _die_at(at)
                work()
                os._exit(0)
            except BaseException:  # noqa: BLE001 - must not return into pytest
                os._exit(3)
        _, status = os.waitpid(child, 0)
        if os.WIFEXITED(status):
            assert os.WEXITSTATUS(status) == 0, f"the work failed at statement {at}"
            return at - 1
        assert os.WTERMSIG(status) == signal.SIGKILL
        after_death(at)
    raise AssertionError("the work never got through")


def _settings(baseline: bool = False) -> dict[str, Any]:
    loaded = yaml.safe_load((REPO_ROOT / "config/default.yaml").read_text(encoding="utf-8"))
    loaded["risk"]["baseline"]["enabled"] = baseline
    return loaded


def _analyse(target: Path | str, baseline: bool = False) -> str:
    result = AnalysisEngine(open_repository(target)).run(
        source_for("json", DEMO), _settings(baseline)
    )
    return result.run.run_id


def _stored(repository: SqlAnalysisRepository, run_id: str) -> tuple[object, ...]:
    return (
        repository.get_findings(run_id),
        repository.get_events(run_id),
        repository.get_incidents(run_id),
    )


@pytest.fixture
def expected(tmp_path: Path) -> tuple[object, ...]:
    repository = open_repository(tmp_path / "expected.db")
    repository.initialise()
    run_id = _analyse(tmp_path / "expected.db")
    assert repository.get_findings(run_id)
    return _stored(repository, run_id)


def test_a_first_analysis_is_complete_or_not_finished(
    database: Path | str, repository: SqlAnalysisRepository, expected: tuple[object, ...]
) -> None:
    def look(at: int) -> None:
        for run in repository.list_runs():
            assert run.status is RunStatus.RUNNING, at
            assert repository.get_findings(run.run_id) == (), at
        # The next start of the service says so, and nobody waits for ever.
        repository.reset_orphaned_runs()
        assert all(r.status is RunStatus.FAILED for r in repository.list_runs())

    deaths = survivors(lambda: _analyse(database), look)
    assert deaths > 20
    (run,) = repository.list_runs()
    assert run.status is RunStatus.COMPLETED and run.error_message is None
    assert _stored(repository, run.run_id) == expected


def test_a_finished_result_survives_a_repetition_that_dies(
    database: Path | str, repository: SqlAnalysisRepository, expected: tuple[object, ...]
) -> None:
    run_id = _analyse(database)

    def look(at: int) -> None:
        repository.reset_orphaned_runs()
        (run,) = repository.list_runs()
        assert run.status is RunStatus.COMPLETED, at
        assert _stored(repository, run_id) == expected, at

    assert survivors(lambda: _analyse(database), look) > 20


def test_what_was_learned_is_learned_once(
    database: Path | str, repository: SqlAnalysisRepository
) -> None:
    before = repository.baseline_digest()
    seen: set[str] = set()
    survivors(
        lambda: _analyse(database, baseline=True),
        lambda _: seen.add(repository.baseline_digest()),
    )
    after = repository.baseline_digest()
    assert seen <= {before, after}


def test_a_decision_and_its_audit_entry_are_saved_together(
    database: Path | str, repository: SqlAnalysisRepository
) -> None:
    run_id = _analyse(database)
    finding = repository.get_findings(run_id)[0].finding_id
    log = open_audit_log(database)

    def together(_: int = 0) -> None:
        assert len(repository.decision_history(run_id, finding)) == len(
            log.entries(100, action="finding.decided")
        )
        assert log.verify().intact

    survivors(
        lambda: open_repository(database).add_decision(
            run_id, finding, Verdict.CONFIRMED, note="", decided_by="test",
            decided_at=datetime.now(timezone.utc),
        ),
        together,
    )
    together()
    assert log.verify().entries == 1


def test_a_key_and_its_audit_entry_are_saved_together(database: Path | str) -> None:
    keys, log = KeyStore(database), open_audit_log(database)

    def together(_: int = 0) -> None:
        assert len(keys.list()) == log.verify().entries
        assert log.verify().intact

    survivors(lambda: KeyStore(database).create("somebody", Role.VIEWER), together)
    together()
    assert len(keys.list()) == 1


def test_a_run_is_deleted_completely_or_not_at_all(
    database: Path | str, repository: SqlAnalysisRepository, expected: tuple[object, ...]
) -> None:
    run_id = _analyse(database)
    log = open_audit_log(database)

    def whole(at: int) -> None:
        assert _stored(repository, run_id) == expected, at
        assert repository.contradictions() == [] and log.verify().entries == 0

    assert survivors(
        lambda: open_repository(database).delete_runs([run_id], actor="test", reason="test"), whole
    ) > 5
    assert repository.list_runs() == () and repository.contradictions() == []
    assert log.verify().entries == 1
