"""The two databases the platform can store in, behind one small interface.

Everything above this module is written in SQL that both understand. What really
differs - connecting, starting a write transaction, a few column types - lives
here, so the repository has one implementation and cannot drift between them
(ADR-18).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlsplit, urlunsplit

from phantom_core.domain.errors import ConfigurationError, StorageError

POSTGRES_SCHEMES = ("postgresql", "postgres")
#: Any fixed number; every writer of this application asks for the same one.
_WRITE_LOCK = 0x5048_414E


class Cursor(Protocol):
    @property
    def rowcount(self) -> int: ...

    def fetchone(self) -> Any: ...

    def fetchall(self) -> list[Any]: ...

    def __iter__(self) -> Iterator[Any]: ...


class Connection(Protocol):
    """Rows come back addressable by column name; parameters are written ``?``."""

    def execute(self, sql: str, parameters: Sequence[object] = ..., /) -> Cursor: ...

    def executemany(self, sql: str, rows: Iterable[Sequence[object]], /) -> object: ...


class Database(Protocol):
    @property
    def label(self) -> str:
        """Safe to print: never contains a password."""
        ...

    def connect(self) -> AbstractContextManager[Connection]: ...

    def transaction(self) -> AbstractContextManager[Connection]: ...

    def run_script(self, script: str) -> None: ...


class SqliteDatabase:
    """A file. The default: nothing to install, nothing to administer (ADR-4)."""

    def __init__(self, path: Path | str) -> None:
        self._path = str(path)

    @property
    def label(self) -> str:
        return self._path

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = sqlite3.connect(self._path, isolation_level=None)
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database {self._path}: {exc}") from exc
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
        except sqlite3.Error as exc:
            raise StorageError(f"database operation failed: {exc}") from exc
        finally:
            connection.close()

    @contextmanager
    def connect(self) -> Iterator[Connection]:
        with self._open() as connection:
            yield connection

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        with self._open() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def run_script(self, script: str) -> None:
        with self._open() as connection:
            connection.executescript(script)


class _PostgresConnection:
    """Accepts the ``?`` placeholders the shared SQL is written with."""

    def __init__(self, raw: Any) -> None:
        self._raw = raw

    @staticmethod
    def _translate(sql: str) -> str:
        # The shared SQL holds neither a literal "?" nor a "%"; a test checks it.
        return sql.replace("?", "%s")

    def execute(self, sql: str, parameters: Sequence[object] = (), /) -> Cursor:
        cursor: Cursor = self._raw.execute(self._translate(sql), tuple(parameters))
        return cursor

    def executemany(self, sql: str, rows: Iterable[Sequence[object]], /) -> None:
        with self._raw.cursor() as cursor:
            cursor.executemany(self._translate(sql), list(rows))


class PostgresDatabase:
    """A PostgreSQL server, for several processes sharing one history."""

    def __init__(self, url: str) -> None:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise ConfigurationError(
                'PostgreSQL needs an extra package: pip install -e ".[postgres]"'
            ) from exc
        self._psycopg: Any = psycopg
        self._row_factory: Any = dict_row
        self._url = url

    @property
    def label(self) -> str:
        return without_password(self._url)

    @contextmanager
    def _open(self, *, autocommit: bool) -> Iterator[Any]:
        error = self._psycopg.Error
        try:
            raw = self._psycopg.connect(
                self._url,
                autocommit=autocommit,
                row_factory=self._row_factory,
                connect_timeout=10,
                client_encoding="utf8",
            )
        except error as exc:
            raise StorageError(f"cannot open database {self.label}: {self._clean(exc)}") from None
        try:
            yield raw
        except (error, UnicodeEncodeError) as exc:
            raise StorageError(f"database operation failed: {self._clean(exc)}") from exc
        finally:
            raw.close()

    def _clean(self, exc: BaseException) -> str:
        """One line, and without the password should a driver ever repeat it."""
        text = " ".join(str(exc).split())
        password = urlsplit(self._url).password
        for secret in {password, unquote(password)} if password else ():
            text = text.replace(secret, "***")
        return text

    @contextmanager
    def connect(self) -> Iterator[Connection]:
        with self._open(autocommit=True) as raw:
            yield _PostgresConnection(raw)

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        with self._open(autocommit=False) as raw:
            # SQLite's BEGIN IMMEDIATE lets one writer in at a time, and saving a
            # result (delete the old rows, insert the new) relies on that. The
            # lock gives the same guarantee and ends with the transaction.
            raw.execute("SELECT pg_advisory_xact_lock(%s)", (_WRITE_LOCK,))
            try:
                yield _PostgresConnection(raw)
            except BaseException:
                raw.rollback()
                raise
            raw.commit()

    def run_script(self, script: str) -> None:
        with self._open(autocommit=False) as raw:
            # Two processes starting together must not create the same table twice.
            raw.execute("SELECT pg_advisory_xact_lock(%s)", (_WRITE_LOCK,))
            raw.execute(to_postgres_schema(script))
            raw.commit()


def to_postgres_schema(script: str) -> str:
    """The shared schema in PostgreSQL's types.

    ``REAL`` is 8 bytes in SQLite and 4 in PostgreSQL, where a stored score would
    come back rounded. Text sorts by code point in SQLite and by the server's
    language in PostgreSQL, where the order of findings would depend on the
    machine; ``COLLATE "C"`` is the same order as SQLite's.
    """
    lines = []
    for line in script.splitlines():
        code, dashes, comment = line.partition("--")
        code = code.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        code = code.replace(" REAL", " DOUBLE PRECISION").replace(" TEXT", ' TEXT COLLATE "C"')
        lines.append(code + dashes + comment)
    return "\n".join(lines)


def without_password(url: str) -> str:
    parts = urlsplit(url)
    host = parts.netloc.rpartition("@")[2]
    user = f"{parts.username}@" if parts.username else ""
    # The query can carry a password too (?password=...), so it is left out.
    return urlunsplit((parts.scheme, user + host, parts.path, "", ""))


def open_database(target: Path | str) -> Database:
    """A path or ``sqlite:///path`` is a file; ``postgresql://...`` is a server."""
    text = str(target)
    scheme, separator, rest = text.partition("://")
    if not separator:
        return SqliteDatabase(text)
    if scheme in POSTGRES_SCHEMES:
        return PostgresDatabase(text)
    if scheme == "sqlite":
        path = rest.removeprefix("/")
        if not path:
            raise ConfigurationError("sqlite:/// needs a file path after it")
        return SqliteDatabase(path)
    raise ConfigurationError(
        f"unknown database type '{scheme}'; use a file path, sqlite:///path or postgresql://..."
    )


def database_target(
    explicit: str | None, environment: str | None, settings: Mapping[str, object]
) -> str:
    """Command line, then PHANTOM_CORE_DB, then ``storage.database_url``."""
    if explicit:
        return explicit
    if environment:
        return environment
    storage = settings.get("storage", {})
    url = storage.get("database_url") if isinstance(storage, Mapping) else None
    return str(url) if url else "phantom_core.db"
