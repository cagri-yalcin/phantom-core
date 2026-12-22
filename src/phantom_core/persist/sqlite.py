"""The default store: one SQLite file."""

from __future__ import annotations

from pathlib import Path

from phantom_core.persist.database import SqliteDatabase
from phantom_core.persist.repository import SCHEMA_VERSION, SqlAnalysisRepository


class SqliteAnalysisRepository(SqlAnalysisRepository):
    def __init__(self, database: Path | str = "phantom_core.db") -> None:
        super().__init__(SqliteDatabase(database))


__all__ = ["SCHEMA_VERSION", "SqliteAnalysisRepository"]
