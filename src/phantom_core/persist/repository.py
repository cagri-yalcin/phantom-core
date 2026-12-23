"""SQL adapter for :class:`~phantom_core.ports.AnalysisRepository`.

One implementation for both databases: SQLite, the default, because the platform
must run with no service to administer (ADR-4), and PostgreSQL for several
processes sharing one history (ADR-18). The SQL here is the part both
understand; ``persist.database`` holds what differs.

Writes are idempotent. A re-run with the same fingerprint reuses its run row and
replaces findings on their content-derived keys, so re-running an analysis does
not grow the database (FR-5.3, AC-6).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from phantom_core.domain.errors import RunNotFoundError
from phantom_core.domain.models import (
    AnalysisResult,
    Contribution,
    Decision,
    DuplicateRecord,
    Event,
    Finding,
    Fingerprint,
    Incident,
    IngestResult,
    PluginRun,
    PluginStatus,
    RejectedRecord,
    RiskLevel,
    RiskScore,
    RuleTriage,
    RunMeta,
    RunStatus,
    Stage,
    Verdict,
)
from phantom_core.persist.audit import AUDIT_SCHEMA, announce, append
from phantom_core.persist.database import SCHEMA_VERSION, Connection, Database, prepare
from phantom_core.ports import Observation

_SCHEMA = """
-- A submitted API job, from the moment it is accepted. A run row only exists
-- once the engine has read the data and computed the fingerprint; without this
-- table a queued job, or one that failed before that point, was invisible
-- (GET returned 404) and was lost on restart (AIL-028).
CREATE TABLE IF NOT EXISTS jobs (
    job_id        TEXT PRIMARY KEY,
    status        TEXT NOT NULL,
    submitted_at  TEXT NOT NULL,
    error_code    TEXT,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id          TEXT PRIMARY KEY,
    fingerprint     TEXT NOT NULL UNIQUE,
    created_at      TEXT NOT NULL,
    status          TEXT NOT NULL,
    data_hash       TEXT NOT NULL,
    config_hash     TEXT NOT NULL,
    ruleset_version TEXT NOT NULL,
    code_version    TEXT NOT NULL,
    baseline_state  TEXT NOT NULL DEFAULT 'disabled',
    reference_time  TEXT,
    valid_count     INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    invalid_count   INTEGER NOT NULL DEFAULT 0,
    total_records   INTEGER NOT NULL DEFAULT 0,
    error_code      TEXT,
    error_message   TEXT
);

CREATE TABLE IF NOT EXISTS events (
    run_id     TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    event_id   TEXT NOT NULL,
    timestamp  TEXT NOT NULL,
    source     TEXT NOT NULL,
    asset_id   TEXT NOT NULL,
    event_type TEXT NOT NULL,
    severity   INTEGER NOT NULL CHECK (severity BETWEEN 0 AND 4),
    actor      TEXT NOT NULL,
    PRIMARY KEY (run_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_events_actor_time ON events(run_id, actor, timestamp);
CREATE INDEX IF NOT EXISTS idx_events_asset_time ON events(run_id, asset_id, timestamp);

CREATE TABLE IF NOT EXISTS rejected_records (
    run_id  TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    line_no INTEGER NOT NULL,
    raw     TEXT NOT NULL,
    reasons TEXT NOT NULL,
    PRIMARY KEY (run_id, line_no)
);

CREATE TABLE IF NOT EXISTS duplicate_records (
    run_id    TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    line_no   INTEGER NOT NULL,
    event_id  TEXT NOT NULL,
    identical INTEGER NOT NULL,
    PRIMARY KEY (run_id, line_no)
);

CREATE TABLE IF NOT EXISTS incidents (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    incident_id TEXT NOT NULL,
    actors      TEXT NOT NULL,
    assets      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    ended_at    TEXT NOT NULL,
    stages      TEXT NOT NULL,
    event_ids   TEXT NOT NULL,
    PRIMARY KEY (run_id, incident_id)
);

CREATE TABLE IF NOT EXISTS findings (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    finding_id  TEXT NOT NULL,
    incident_id TEXT,
    rule_id     TEXT NOT NULL,
    plugin      TEXT NOT NULL,
    title       TEXT NOT NULL,
    level       TEXT NOT NULL,
    score       REAL NOT NULL,
    raw_score   REAL NOT NULL,
    details     TEXT NOT NULL,
    PRIMARY KEY (run_id, finding_id)
);
CREATE INDEX IF NOT EXISTS idx_findings_score ON findings(run_id, score DESC);

CREATE TABLE IF NOT EXISTS finding_evidence (
    run_id     TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    event_id   TEXT NOT NULL,
    position   INTEGER NOT NULL,
    PRIMARY KEY (run_id, finding_id, event_id)
);

CREATE TABLE IF NOT EXISTS contributions (
    run_id     TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    position   INTEGER NOT NULL,
    name       TEXT NOT NULL,
    value      REAL NOT NULL,
    weight     REAL NOT NULL,
    inputs     TEXT NOT NULL,
    reason     TEXT NOT NULL,
    PRIMARY KEY (run_id, finding_id, name)
);

CREATE TABLE IF NOT EXISTS plugin_runs (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    plugin      TEXT NOT NULL,
    status      TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    findings    INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    PRIMARY KEY (run_id, plugin)
);

-- A queued job gets an id before its fingerprint is known. When the engine
-- resolves that fingerprint to an existing run, the queued id is kept here so
-- the API can still answer GET /analyses/{queued_id} (see ADR-8).
CREATE TABLE IF NOT EXISTS run_aliases (
    alias_id TEXT PRIMARY KEY,
    run_id   TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE
);

-- Analyst decisions (ADR-15). Append-only: a change of mind is a new row, so
-- the history shows who decided what and when. Deliberately no foreign key to
-- runs: findings are deleted and rewritten on every re-run, decisions are not.
CREATE TABLE IF NOT EXISTS decisions (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id      TEXT NOT NULL,
    evidence_digest TEXT NOT NULL,
    rule_id         TEXT NOT NULL,
    run_id          TEXT NOT NULL,
    verdict         TEXT NOT NULL CHECK (verdict IN ('open', 'confirmed', 'false_positive')),
    note            TEXT NOT NULL,
    decided_by      TEXT NOT NULL,
    decided_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_decisions_finding ON decisions(finding_id, evidence_digest, seq);

CREATE TABLE IF NOT EXISTS baselines (
    scope   TEXT NOT NULL,
    key     TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    n       INTEGER NOT NULL,
    mean    REAL NOT NULL,
    m2      REAL NOT NULL,
    PRIMARY KEY (scope, key, rule_id)
);
"""


class SqlAnalysisRepository:
    """Every driver error leaves as a ``StorageError``; the core never sees one."""

    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------ plumbing

    def _connect(self) -> AbstractContextManager[Connection]:
        return self._database.connect()

    def _transaction(self) -> AbstractContextManager[Connection]:
        return self._database.transaction()

    def initialise(self) -> None:
        prepare(self._database, _SCHEMA + AUDIT_SCHEMA)
        with self._connect() as connection:
            if connection.execute("SELECT version FROM schema_version").fetchone():
                return
        with self._transaction() as connection:
            # Asked again under the write lock: another process may have been faster.
            if connection.execute("SELECT version FROM schema_version").fetchone() is None:
                connection.execute(
                    "INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,)
                )

    # ----------------------------------------------------------------- runs

    def find_run_by_fingerprint(self, fingerprint: str) -> RunMeta | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM runs WHERE fingerprint = ?", (fingerprint,)
            ).fetchone()
        return _run_from_row(row) if row else None

    def create_run(self, run: RunMeta) -> RunMeta:
        with self._transaction() as connection:
            # Looked up again here, under the write lock. The engine asked before
            # reading the data; an identical analysis started at the same moment
            # may have stored its row since, and only one may exist (AIL-038).
            owner = connection.execute(
                "SELECT run_id, created_at, status FROM runs WHERE fingerprint = ?",
                (run.fingerprint.value,),
            ).fetchone()
            if owner is not None and owner["status"] == RunStatus.COMPLETED.value:
                # A finished result stays finished until save_result replaces it
                # in one step. Marked as running here, it was turned into a
                # failed one when the repetition was interrupted (AIL-048).
                return replace(
                    run,
                    run_id=str(owner["run_id"]),
                    created_at=datetime.fromisoformat(str(owner["created_at"])),
                    status=RunStatus.COMPLETED,
                )
            if owner is not None:
                run = replace(
                    run,
                    run_id=str(owner["run_id"]),
                    created_at=datetime.fromisoformat(str(owner["created_at"])),
                )
            # Upsert, never INSERT OR REPLACE. On a primary-key conflict SQLite
            # implements REPLACE as DELETE followed by INSERT, which fires
            # ON DELETE CASCADE and silently removes this run's aliases, events
            # and findings. ON CONFLICT ... DO UPDATE leaves the row in place.
            connection.execute(
                """
                INSERT INTO runs (
                    run_id, fingerprint, created_at, status, data_hash, config_hash,
                    ruleset_version, code_version, baseline_state, reference_time,
                    valid_count, duplicate_count, invalid_count, total_records,
                    error_code, error_message
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(run_id) DO UPDATE SET
                    fingerprint     = excluded.fingerprint,
                    status          = excluded.status,
                    data_hash       = excluded.data_hash,
                    config_hash     = excluded.config_hash,
                    ruleset_version = excluded.ruleset_version,
                    code_version    = excluded.code_version,
                    baseline_state  = excluded.baseline_state,
                    reference_time  = excluded.reference_time,
                    valid_count     = excluded.valid_count,
                    duplicate_count = excluded.duplicate_count,
                    invalid_count   = excluded.invalid_count,
                    error_code      = excluded.error_code,
                    error_message   = excluded.error_message
                """,
                (
                    run.run_id,
                    run.fingerprint.value,
                    run.created_at.isoformat(),
                    run.status.value,
                    run.fingerprint.data_hash,
                    run.fingerprint.config_hash,
                    run.fingerprint.ruleset_version,
                    run.fingerprint.code_version,
                    run.fingerprint.baseline_state,
                    run.reference_time.isoformat() if run.reference_time else None,
                    run.valid_count,
                    run.duplicate_count,
                    run.invalid_count,
                    0,
                    run.error_code,
                    run.error_message,
                ),
            )
        return run

    def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        with self._transaction() as connection:
            connection.execute(
                "UPDATE runs SET status = ?, error_code = ?, error_message = ? WHERE run_id = ?",
                (status.value, error_code, error_message, run_id),
            )

    def get_run(self, run_id: str) -> RunMeta | None:
        """Look up a run by its id, or by an alias a queued job was given."""
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                alias = connection.execute(
                    "SELECT run_id FROM run_aliases WHERE alias_id = ?", (run_id,)
                ).fetchone()
                if alias is not None:
                    row = connection.execute(
                        "SELECT * FROM runs WHERE run_id = ?", (alias["run_id"],)
                    ).fetchone()
        return _run_from_row(row) if row else None

    def resolve_run_id(self, run_id: str) -> str:
        """Return the canonical run id for an id that may be an alias."""
        with self._connect() as connection:
            exists = connection.execute(
                "SELECT 1 FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if exists is not None:
                return run_id
            alias = connection.execute(
                "SELECT run_id FROM run_aliases WHERE alias_id = ?", (run_id,)
            ).fetchone()
        return str(alias["run_id"]) if alias else run_id

    def add_run_alias(self, alias_id: str, run_id: str) -> None:
        if alias_id == run_id:
            return
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO run_aliases (alias_id, run_id) VALUES (?, ?) "
                "ON CONFLICT(alias_id) DO UPDATE SET run_id = excluded.run_id",
                (alias_id, run_id),
            )

    def list_runs(self, limit: int = 50) -> tuple[RunMeta, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, run_id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return tuple(_run_from_row(r) for r in rows)

    def delete_runs(self, run_ids: Sequence[str], *, actor: str, reason: str) -> int:
        """Remove runs with everything read and found in them. Returns how many.

        Decisions stay, because the hit rate of a rule must not change when old
        data goes; they hold ids and a note, no events (ADR-15, ADR-22). Every
        removal is an entry of the audit log, in the same transaction.
        """
        entries = []
        with self._transaction() as connection:
            for run_id in run_ids:
                run = connection.execute(
                    "SELECT data_hash, valid_count FROM runs WHERE run_id = ?", (run_id,)
                ).fetchone()
                if run is None:
                    raise RunNotFoundError(f"no run {run_id}; nothing was deleted")
                connection.execute(
                    "DELETE FROM jobs WHERE job_id = ? OR job_id IN "
                    "(SELECT alias_id FROM run_aliases WHERE run_id = ?)",
                    (run_id, run_id),
                )
                # These two have no foreign key, so nothing removes them by itself.
                connection.execute("DELETE FROM finding_evidence WHERE run_id = ?", (run_id,))
                connection.execute("DELETE FROM contributions WHERE run_id = ?", (run_id,))
                connection.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
                entries.append(
                    append(
                        connection, actor=actor, action="run.deleted", target=run_id,
                        detail={
                            "data_hash": run["data_hash"], "events": int(run["valid_count"]),
                            "reason": reason,
                        },
                    )
                )
        for entry in entries:
            announce(entry)
        return len(entries)

    def runs_to_prune(
        self, *, before: datetime | None = None, keep: int | None = None
    ) -> tuple[RunMeta, ...]:
        """Runs older than ``before`` and not among the ``keep`` newest ones.

        A run that is being computed is never among them.
        """
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, run_id DESC"
            ).fetchall()
        return tuple(
            run
            for position, run in enumerate(_run_from_row(row) for row in rows)
            if run.status in (RunStatus.COMPLETED, RunStatus.FAILED)
            and (keep is None or position >= keep)
            and (before is None or run.created_at < before)
        )

    def contradictions(self) -> list[str]:
        """What the tables say about each other that cannot be true."""
        questions = {
            "run {id} says {a} events and holds {b}": (
                "SELECT r.run_id AS id, r.valid_count AS a, COUNT(e.event_id) AS b FROM runs r "
                "LEFT JOIN events e ON e.run_id = r.run_id WHERE r.status = 'completed' "
                "GROUP BY r.run_id, r.valid_count HAVING r.valid_count != COUNT(e.event_id)"
            ),
            "run {id}: finding {a} names event {b}, which is not stored": (
                "SELECT f.run_id AS id, f.finding_id AS a, f.event_id AS b "
                "FROM finding_evidence f LEFT JOIN events e "
                "ON e.run_id = f.run_id AND e.event_id = f.event_id WHERE e.event_id IS NULL"
            ),
            "run {id}: finding {a} has no evidence": (
                "SELECT f.run_id AS id, f.finding_id AS a, 0 AS b FROM findings f "
                "LEFT JOIN finding_evidence v ON v.run_id = f.run_id "
                "AND v.finding_id = f.finding_id WHERE v.finding_id IS NULL"
            ),
            "run {id}: reasons for a finding {a} that does not exist": (
                "SELECT DISTINCT c.run_id AS id, c.finding_id AS a, 0 AS b FROM contributions c "
                "LEFT JOIN findings f ON f.run_id = c.run_id AND f.finding_id = c.finding_id "
                "WHERE f.finding_id IS NULL"
            ),
        }
        found = []
        with self._connect() as connection:
            for text, sql in questions.items():
                rows = connection.execute(f"{sql} ORDER BY 1, 2 LIMIT 20").fetchall()
                found += [text.format(id=r["id"], a=r["a"], b=r["b"]) for r in rows]
        return found

    # ----------------------------------------------------------------- jobs

    def create_job(self, job_id: str, submitted_at: str) -> None:
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO jobs (job_id, status, submitted_at) VALUES (?, ?, ?)",
                (job_id, RunStatus.QUEUED.value, submitted_at),
            )

    def update_job(
        self,
        job_id: str,
        status: RunStatus,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        with self._transaction() as connection:
            connection.execute(
                "UPDATE jobs SET status = ?, error_code = ?, error_message = ? WHERE job_id = ?",
                (status.value, error_code, error_message, job_id),
            )

    def get_job(self, job_id: str) -> dict[str, str | None] | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def reset_orphaned_runs(self) -> int:
        """Mark runs and jobs left unfinished by a crash as failed. Returns how many."""
        with self._transaction() as connection:
            connection.execute(
                """
                UPDATE jobs SET status = ?, error_code = ?, error_message = ?
                WHERE status IN (?, ?)
                """,
                (
                    RunStatus.FAILED.value,
                    "INTERNAL_ERROR",
                    "the server stopped before this job finished; submit it again",
                    RunStatus.RUNNING.value,
                    RunStatus.QUEUED.value,
                ),
            )
            cursor = connection.execute(
                """
                UPDATE runs SET status = ?, error_code = ?, error_message = ?
                WHERE status IN (?, ?)
                """,
                (
                    RunStatus.FAILED.value,
                    "INTERNAL_ERROR",
                    "run was interrupted before completion",
                    RunStatus.RUNNING.value,
                    RunStatus.QUEUED.value,
                ),
            )
            return int(cursor.rowcount or 0)

    # --------------------------------------------------------------- result

    def save_result(self, result: AnalysisResult) -> None:
        """Write the whole result in one transaction, replacing any previous rows."""
        run = result.run
        with self._transaction() as connection:
            connection.execute(
                """
                UPDATE runs SET status = ?, reference_time = ?, valid_count = ?,
                       duplicate_count = ?, invalid_count = ?, total_records = ?,
                       error_code = ?, error_message = ?
                WHERE run_id = ?
                """,
                (
                    run.status.value,
                    run.reference_time.isoformat() if run.reference_time else None,
                    result.ingest.valid_count,
                    result.ingest.duplicate_count,
                    result.ingest.invalid_count,
                    result.ingest.total_records,
                    run.error_code,
                    run.error_message,
                    run.run_id,
                ),
            )

            # Replace rather than append: a re-run must not grow the tables.
            for table in (
                "events", "rejected_records", "duplicate_records", "incidents",
                "findings", "finding_evidence", "contributions", "plugin_runs",
            ):
                connection.execute(f"DELETE FROM {table} WHERE run_id = ?", (run.run_id,))

            connection.executemany(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
                [
                    (
                        run.run_id, e.event_id, e.timestamp.isoformat(), e.source,
                        e.asset_id, e.event_type, e.severity, e.actor,
                    )
                    for e in result.ingest.events
                ],
            )
            connection.executemany(
                "INSERT INTO rejected_records VALUES (?,?,?,?)",
                [
                    (
                        run.run_id, r.line_no,
                        json.dumps(dict(r.raw), ensure_ascii=False, sort_keys=True),
                        json.dumps(list(r.reasons), ensure_ascii=False),
                    )
                    for r in result.ingest.rejected
                ],
            )
            connection.executemany(
                "INSERT INTO duplicate_records VALUES (?,?,?,?)",
                [
                    (run.run_id, d.line_no, d.event_id, int(d.identical))
                    for d in result.ingest.duplicates
                ],
            )
            connection.executemany(
                "INSERT INTO incidents VALUES (?,?,?,?,?,?,?,?)",
                [
                    (
                        run.run_id, i.incident_id,
                        json.dumps(sorted(i.actors)), json.dumps(sorted(i.assets)),
                        i.started_at.isoformat(), i.ended_at.isoformat(),
                        json.dumps([s.value for s in i.stages]),
                        json.dumps(list(i.event_ids)),
                    )
                    for i in result.incidents
                ],
            )

            for finding in result.findings:
                risk = finding.risk
                connection.execute(
                    "INSERT INTO findings VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        run.run_id, finding.finding_id, finding.incident_id,
                        finding.rule_id, finding.plugin, finding.title,
                        risk.level.value if risk else RiskLevel.INFO.value,
                        risk.score if risk else 0.0,
                        risk.raw if risk else 0.0,
                        json.dumps(dict(finding.details), ensure_ascii=False, sort_keys=True),
                    ),
                )
                connection.executemany(
                    "INSERT INTO finding_evidence VALUES (?,?,?,?)",
                    [
                        (run.run_id, finding.finding_id, event_id, position)
                        for position, event_id in enumerate(finding.evidence)
                    ],
                )
                if risk:
                    connection.executemany(
                        "INSERT INTO contributions VALUES (?,?,?,?,?,?,?,?)",
                        [
                            (
                                run.run_id, finding.finding_id, position, c.name,
                                c.value, c.weight,
                                json.dumps(dict(c.inputs), ensure_ascii=False, sort_keys=True),
                                c.reason,
                            )
                            for position, c in enumerate(risk.contributions)
                        ],
                    )

            connection.executemany(
                "INSERT INTO plugin_runs VALUES (?,?,?,?,?,?)",
                [
                    (
                        run.run_id, p.plugin, p.status.value, p.duration_ms,
                        p.finding_count, p.error,
                    )
                    for p in result.plugin_runs
                ],
            )

    # -------------------------------------------------------------- getters

    def get_events(self, run_id: str) -> tuple[Event, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY timestamp, event_id", (run_id,)
            ).fetchall()
        return tuple(_event_from_row(r) for r in rows)

    def get_findings(self, run_id: str) -> tuple[Finding, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM findings WHERE run_id = ? ORDER BY score DESC, finding_id",
                (run_id,),
            ).fetchall()
            evidence_rows = connection.execute(
                "SELECT finding_id, event_id FROM finding_evidence WHERE run_id = ? "
                "ORDER BY finding_id, position",
                (run_id,),
            ).fetchall()
            contribution_rows = connection.execute(
                "SELECT * FROM contributions WHERE run_id = ? ORDER BY finding_id, position",
                (run_id,),
            ).fetchall()

        evidence: dict[str, list[str]] = {}
        for row in evidence_rows:
            evidence.setdefault(row["finding_id"], []).append(row["event_id"])
        contributions: dict[str, list[Contribution]] = {}
        for row in contribution_rows:
            contributions.setdefault(row["finding_id"], []).append(
                Contribution(
                    name=row["name"],
                    value=float(row["value"]),
                    weight=float(row["weight"]),
                    inputs=json.loads(row["inputs"]),
                    reason=row["reason"],
                )
            )

        return tuple(
            Finding(
                finding_id=r["finding_id"],
                rule_id=r["rule_id"],
                plugin=r["plugin"],
                title=r["title"],
                evidence=tuple(evidence.get(r["finding_id"], [])),
                incident_id=r["incident_id"],
                risk=RiskScore(
                    raw=float(r["raw_score"]),
                    score=float(r["score"]),
                    level=RiskLevel(r["level"]),
                    contributions=tuple(contributions.get(r["finding_id"], [])),
                ),
                details=json.loads(r["details"]),
            )
            for r in rows
        )

    def get_evidence(
        self, run_id: str, finding_id: str, limit: int
    ) -> tuple[int, tuple[Event, ...]]:
        with self._connect() as connection:
            known = connection.execute(
                "SELECT 1 FROM findings WHERE run_id = ? AND finding_id = ?",
                (run_id, finding_id),
            ).fetchone()
            if known is None:
                raise RunNotFoundError(f"no finding {finding_id} in run {run_id}")
            total = connection.execute(
                "SELECT COUNT(*) AS n FROM finding_evidence WHERE run_id = ? AND finding_id = ?",
                (run_id, finding_id),
            ).fetchone()["n"]
            rows = connection.execute(
                "SELECT e.* FROM finding_evidence fe JOIN events e "
                "ON e.run_id = fe.run_id AND e.event_id = fe.event_id "
                "WHERE fe.run_id = ? AND fe.finding_id = ? "
                "ORDER BY e.timestamp, e.event_id LIMIT ?",
                (run_id, finding_id, limit),
            ).fetchall()
        return int(total), tuple(_event_from_row(r) for r in rows)

    def get_incidents(self, run_id: str) -> tuple[Incident, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM incidents WHERE run_id = ? ORDER BY started_at, incident_id",
                (run_id,),
            ).fetchall()
        return tuple(
            Incident(
                incident_id=r["incident_id"],
                actors=frozenset(json.loads(r["actors"])),
                assets=frozenset(json.loads(r["assets"])),
                started_at=datetime.fromisoformat(r["started_at"]),
                ended_at=datetime.fromisoformat(r["ended_at"]),
                stages=tuple(Stage(s) for s in json.loads(r["stages"])),
                event_ids=tuple(json.loads(r["event_ids"])),
            )
            for r in rows
        )

    def get_ingest_summary(self, run_id: str) -> IngestResult | None:
        run = self.get_run(run_id)
        if run is None:
            return None
        with self._connect() as connection:
            rejected_rows = connection.execute(
                "SELECT * FROM rejected_records WHERE run_id = ? ORDER BY line_no", (run_id,)
            ).fetchall()
            duplicate_rows = connection.execute(
                "SELECT * FROM duplicate_records WHERE run_id = ? ORDER BY line_no", (run_id,)
            ).fetchall()
            total_row = connection.execute(
                "SELECT total_records FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return IngestResult(
            events=self.get_events(run_id),
            duplicates=tuple(
                DuplicateRecord(
                    line_no=int(r["line_no"]),
                    event_id=r["event_id"],
                    identical=bool(r["identical"]),
                )
                for r in duplicate_rows
            ),
            rejected=tuple(
                RejectedRecord(
                    line_no=int(r["line_no"]),
                    raw=json.loads(r["raw"]),
                    reasons=tuple(json.loads(r["reasons"])),
                )
                for r in rejected_rows
            ),
            total_records=int(total_row["total_records"]) if total_row else 0,
        )

    def get_plugin_runs(self, run_id: str) -> tuple[PluginRun, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM plugin_runs WHERE run_id = ? ORDER BY plugin", (run_id,)
            ).fetchall()
        return tuple(
            PluginRun(
                plugin=r["plugin"],
                status=PluginStatus(r["status"]),
                duration_ms=int(r["duration_ms"]),
                finding_count=int(r["findings"]),
                error=r["error"],
            )
            for r in rows
        )

    # ------------------------------------------------------------ decisions

    def add_decision(
        self,
        run_id: str,
        finding_id: str,
        verdict: Verdict,
        *,
        note: str,
        decided_by: str,
        decided_at: datetime,
    ) -> Decision:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT rule_id FROM findings WHERE run_id = ? AND finding_id = ?",
                (run_id, finding_id),
            ).fetchone()
            if row is None:
                raise RunNotFoundError(f"no finding {finding_id} in run {run_id}")
            decision = Decision(
                finding_id=finding_id,
                evidence_digest=_evidence_digests(connection, run_id, finding_id)[finding_id],
                rule_id=row["rule_id"],
                run_id=run_id,
                verdict=verdict,
                note=note,
                decided_by=decided_by,
                decided_at=decided_at.astimezone(timezone.utc),
            )
            connection.execute(
                "INSERT INTO decisions (finding_id, evidence_digest, rule_id, run_id, verdict, "
                "note, decided_by, decided_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    decision.finding_id, decision.evidence_digest, decision.rule_id,
                    decision.run_id, decision.verdict.value, decision.note,
                    decision.decided_by, decision.decided_at.isoformat(),
                ),
            )
            entry = append(
                connection,
                actor=decided_by,
                action="finding.decided",
                target=finding_id,
                detail={"run_id": run_id, "rule_id": decision.rule_id, "verdict": verdict.value},
            )
        announce(entry)
        return decision

    def current_decisions(self, run_id: str) -> dict[str, Decision]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT d.* FROM decisions d JOIN findings f "
                "ON f.finding_id = d.finding_id AND f.run_id = ? ORDER BY d.seq",
                (run_id,),
            ).fetchall()
            if not rows:
                return {}
            digests = _evidence_digests(connection, run_id)
        # Rows are oldest first, so the last matching one wins.
        return {
            r["finding_id"]: _decision_from_row(r)
            for r in rows
            if digests.get(r["finding_id"]) == r["evidence_digest"]
        }

    def decision_history(self, run_id: str, finding_id: str) -> tuple[Decision, ...]:
        with self._connect() as connection:
            digest = _evidence_digests(connection, run_id, finding_id).get(finding_id)
            if digest is None:
                raise RunNotFoundError(f"no finding {finding_id} in run {run_id}")
            rows = connection.execute(
                "SELECT * FROM decisions WHERE finding_id = ? AND evidence_digest = ? "
                "ORDER BY seq",
                (finding_id, digest),
            ).fetchall()
        return tuple(_decision_from_row(r) for r in rows)

    def triage_summary(self) -> tuple[RuleTriage, ...]:
        """Per rule, count each finding once, by its latest decision."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT rule_id,
                       SUM(CASE WHEN verdict = 'confirmed' THEN 1 ELSE 0 END) AS confirmed,
                       SUM(CASE WHEN verdict = 'false_positive' THEN 1 ELSE 0 END) AS false_positive
                FROM decisions
                WHERE seq IN (
                    SELECT MAX(seq) FROM decisions GROUP BY finding_id, evidence_digest
                ) AND verdict != 'open'
                GROUP BY rule_id ORDER BY rule_id
                """
            ).fetchall()
        return tuple(
            RuleTriage(r["rule_id"], int(r["confirmed"]), int(r["false_positive"])) for r in rows
        )

    # ------------------------------------------------------------ baselines

    def baseline_for(self, scope: str, key: str, rule_id: str) -> tuple[int, float, float]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT n, mean, m2 FROM baselines WHERE scope = ? AND key = ? AND rule_id = ?",
                (scope, key, rule_id),
            ).fetchone()
        if row is None or int(row["n"]) < 2:
            return (int(row["n"]) if row else 0, float(row["mean"]) if row else 0.0, 0.0)
        count = int(row["n"])
        return (count, float(row["mean"]), float(row["m2"]) / (count - 1))

    def baseline_digest(self) -> str:
        """Digest of the whole baseline table.

        Scoring consults learned state, so that state has to be part of the run
        fingerprint. Digesting the table rather than the consulted rows avoids a
        circular dependency: which rows get read depends on the findings, which
        depend on the score.
        """
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT scope, key, rule_id, n, mean, m2 FROM baselines "
                "ORDER BY scope, key, rule_id"
            ).fetchall()
        if not rows:
            return "empty"
        payload = "\x1e".join(
            "\x1f".join(
                (
                    str(r["scope"]),
                    str(r["key"]),
                    str(r["rule_id"]),
                    str(int(r["n"])),
                    repr(round(float(r["mean"]), 10)),
                    repr(round(float(r["m2"]), 10)),
                )
            )
            for r in rows
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]

    def update_baselines(self, observations: Sequence[Observation]) -> None:
        """Fold all observations of a run in, or none, using Welford's method.

        One transaction: saved one by one, an interrupted run left a part behind,
        and its repetition counted that part twice (AIL-048).
        """
        with self._transaction() as connection:
            for scope, key, rule_id, observation in observations:
                _learn(connection, scope, key, rule_id, observation)


def _learn(
    connection: Connection, scope: str, key: str, rule_id: str, observation: float
) -> None:
    row = connection.execute(
        "SELECT n, mean, m2 FROM baselines WHERE scope = ? AND key = ? AND rule_id = ?",
        (scope, key, rule_id),
    ).fetchone()
    if row is None:
        connection.execute(
            "INSERT INTO baselines VALUES (?,?,?,?,?,?)",
            (scope, key, rule_id, 1, observation, 0.0),
        )
        return
    count = int(row["n"]) + 1
    mean = float(row["mean"])
    delta = observation - mean
    mean += delta / count
    m2 = float(row["m2"]) + delta * (observation - mean)
    connection.execute(
        "UPDATE baselines SET n = ?, mean = ?, m2 = ? "
        "WHERE scope = ? AND key = ? AND rule_id = ?",
        (count, mean, m2, scope, key, rule_id),
    )


_EVENT_FIELDS = (
    "event_id", "timestamp", "source", "asset_id", "event_type", "severity", "actor",
)


def _evidence_digests(
    connection: Connection, run_id: str, finding_id: str | None = None
) -> dict[str, str]:
    """Digest of the content of each finding's evidence events (all fields)."""
    query = (
        "SELECT fe.finding_id AS finding_id, e.event_id, e.timestamp, e.source, e.asset_id, "
        "e.event_type, e.severity, e.actor "
        "FROM finding_evidence fe JOIN events e "
        "ON e.run_id = fe.run_id AND e.event_id = fe.event_id WHERE fe.run_id = ?"
    )
    params: tuple[str, ...] = (run_id,)
    if finding_id is not None:
        query += " AND fe.finding_id = ?"
        params = (run_id, finding_id)
    hashes: dict[str, hashlib._Hash] = {}
    for row in connection.execute(query + " ORDER BY fe.finding_id, fe.event_id", params):
        digest = hashes.setdefault(row["finding_id"], hashlib.sha256())
        # JSON quotes each field, so ("a", "bc") and ("ab", "c") cannot collide.
        digest.update(json.dumps([row[name] for name in _EVENT_FIELDS]).encode("utf-8"))
    return {key: value.hexdigest()[:32] for key, value in hashes.items()}


def _event_from_row(row: Any) -> Event:
    return Event(
        event_id=row["event_id"],
        timestamp=datetime.fromisoformat(row["timestamp"]),
        source=row["source"],
        asset_id=row["asset_id"],
        event_type=row["event_type"],
        severity=int(row["severity"]),
        actor=row["actor"],
    )


def _decision_from_row(row: Any) -> Decision:
    return Decision(
        finding_id=row["finding_id"],
        evidence_digest=row["evidence_digest"],
        rule_id=row["rule_id"],
        run_id=row["run_id"],
        verdict=Verdict(row["verdict"]),
        note=row["note"],
        decided_by=row["decided_by"],
        decided_at=datetime.fromisoformat(row["decided_at"]),
    )


def _as_count(value: object) -> int:
    """Row values arrive untyped from the driver; a count is always an integer."""
    return int(value) if isinstance(value, (int, float, str)) else 0


def _run_from_row(row: Mapping[str, Any]) -> RunMeta:
    reference = row["reference_time"]
    return RunMeta(
        run_id=str(row["run_id"]),
        fingerprint=Fingerprint(
            data_hash=str(row["data_hash"]),
            config_hash=str(row["config_hash"]),
            ruleset_version=str(row["ruleset_version"]),
            code_version=str(row["code_version"]),
            baseline_state=str(row["baseline_state"]),
        ),
        created_at=datetime.fromisoformat(str(row["created_at"])),
        status=RunStatus(str(row["status"])),
        reference_time=datetime.fromisoformat(str(reference)) if reference else None,
        valid_count=_as_count(row["valid_count"]),
        duplicate_count=_as_count(row["duplicate_count"]),
        invalid_count=_as_count(row["invalid_count"]),
        error_code=str(row["error_code"]) if row["error_code"] else None,
        error_message=str(row["error_message"]) if row["error_message"] else None,
    )

