"""Persistence adapters."""

from __future__ import annotations

from pathlib import Path

from phantom_core.persist.audit import AuditLog
from phantom_core.persist.database import open_database
from phantom_core.persist.repository import SCHEMA_VERSION, SqlAnalysisRepository
from phantom_core.persist.sqlite import SqliteAnalysisRepository


def open_repository(target: Path | str) -> SqlAnalysisRepository:
    """The repository for a file path, ``sqlite:///path`` or ``postgresql://...``."""
    return SqlAnalysisRepository(open_database(target))


def open_audit_log(target: Path | str) -> AuditLog:
    return AuditLog(open_database(target))


__all__ = [
    "AuditLog",
    "SCHEMA_VERSION",
    "SqlAnalysisRepository",
    "SqliteAnalysisRepository",
    "open_audit_log",
    "open_repository",
]
