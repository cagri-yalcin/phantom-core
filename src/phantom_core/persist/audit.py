"""Where the audit log is stored: who did what, in the same database (ADR-20)."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from datetime import datetime, timezone
from typing import Any

from phantom_core.domain.audit import (
    Anchor,
    AuditEntry,
    ChainCheck,
    next_entry,
    verify_chain,
)
from phantom_core.persist.database import Connection, Database, prepare

_logger = logging.getLogger("phantom_core.audit")

# No statement in this package changes or removes a row of this table.
AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    seq      INTEGER PRIMARY KEY,
    at       TEXT NOT NULL,
    actor    TEXT NOT NULL,
    action   TEXT NOT NULL,
    target   TEXT NOT NULL,
    detail   TEXT NOT NULL,
    previous TEXT NOT NULL UNIQUE,
    digest   TEXT NOT NULL
);
"""


def append(
    connection: Connection,
    *,
    actor: str,
    action: str,
    target: str,
    detail: Mapping[str, object] | None = None,
) -> AuditEntry:
    """Add an entry inside the caller's transaction, so that a change and its
    entry are saved together or not at all. The transaction holds the write
    lock, which is what keeps two writers from continuing the same entry.
    """
    row = connection.execute(
        "SELECT seq, digest FROM audit_log ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    entry = next_entry(
        Anchor(int(row["seq"]), row["digest"]) if row else None,
        at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        actor=actor,
        action=action,
        target=target,
        detail=detail or {},
    )
    connection.execute(
        "INSERT INTO audit_log (seq, at, actor, action, target, detail, previous, digest) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            entry.seq, entry.at, entry.actor, entry.action, entry.target, entry.detail,
            entry.previous, entry.digest,
        ),
    )
    return entry


def announce(entry: AuditEntry) -> None:
    """After the commit: put the new head into the service log.

    Logs usually leave the machine. Every such line is an anchor that somebody
    who can write to the database cannot take back.
    """
    _logger.info(
        "audit entry written",
        extra={"action": entry.action, "anchor": f"{entry.seq}:{entry.digest}"},
    )


class AuditLog:
    def __init__(self, database: Database) -> None:
        self._database = database
        prepare(database, AUDIT_SCHEMA)

    def record(
        self,
        *,
        actor: str,
        action: str,
        target: str,
        detail: Mapping[str, object] | None = None,
    ) -> AuditEntry:
        with self._database.transaction() as connection:
            entry = append(connection, actor=actor, action=action, target=target, detail=detail)
        announce(entry)
        return entry

    def entries(
        self, limit: int = 50, *, before: int | None = None, action: str | None = None
    ) -> tuple[AuditEntry, ...]:
        """Newest first."""
        where: list[str] = []
        parameters: list[object] = []
        if before is not None:
            where.append("seq < ?")
            parameters.append(before)
        if action is not None:
            where.append("action = ?")
            parameters.append(action)
        condition = f"WHERE {' AND '.join(where)} " if where else ""
        with self._database.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM audit_log {condition}ORDER BY seq DESC LIMIT ?",
                (*parameters, limit),
            ).fetchall()
        return tuple(_entry(row) for row in rows)

    def everything(self) -> Iterator[AuditEntry]:
        """Oldest first, one row at a time."""
        with self._database.connect() as connection:
            for row in connection.execute("SELECT * FROM audit_log ORDER BY seq"):
                yield _entry(row)

    def verify(self, anchor: Anchor | None = None) -> ChainCheck:
        return verify_chain(self.everything(), anchor)


def _entry(row: Any) -> AuditEntry:
    return AuditEntry(
        int(row["seq"]), row["at"], row["actor"], row["action"], row["target"],
        row["detail"], row["previous"], row["digest"],
    )
