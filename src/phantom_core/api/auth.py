"""API keys and roles (ADR-13).

Three roles, each a superset of the one before:

=========  ===========================================================
viewer     read results: runs, findings, incidents, reports, diffs
analyst    + start an analysis with the configured settings
admin      + change scoring settings for one analysis (config_overrides)
=========  ===========================================================

Overrides sit with admin because they change what a score means: an analyst
who can lower a threshold can make a finding disappear from someone else's
queue. Key management is deliberately not an API endpoint; keys are created
and revoked with the CLI on the machine that owns the database, so a stolen
key can never mint another one.

Key format: ``pck_<key_id>_<secret>``. ``key_id`` is public (it is what logs
and the key list show); only the SHA-256 of ``secret`` is stored. A salted
slow hash is not needed here: the secret is 256 random bits, not a password a
person chose, so there is nothing to brute-force from the hash.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from phantom_core.domain.errors import ConfigurationError, StorageError

KEY_PREFIX = "pck"


class Role(str, Enum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMIN = "admin"

    @property
    def rank(self) -> int:
        return {"viewer": 1, "analyst": 2, "admin": 3}[self.value]

    def allows(self, needed: Role) -> bool:
        return self.rank >= needed.rank


@dataclass(frozen=True)
class Principal:
    key_id: str
    name: str
    role: Role


@dataclass(frozen=True)
class KeyRecord:
    key_id: str
    name: str
    role: Role
    created_at: str
    revoked_at: str | None


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def parse_key(presented: str) -> tuple[str, str] | None:
    """``pck_<id>_<secret>`` -> (id, secret); anything else -> None."""
    parts = presented.strip().split("_", 2)
    if len(parts) != 3 or parts[0] != KEY_PREFIX or not parts[1] or not parts[2]:
        return None
    if not parts[1].isalnum() or len(parts[1]) > 32 or len(parts[2]) > 128:
        return None
    return parts[1], parts[2]


_KEYS_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    key_id      TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    role        TEXT NOT NULL CHECK (role IN ('viewer', 'analyst', 'admin')),
    secret_hash TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    revoked_at  TEXT
);
"""


class KeyStore:
    """API keys in the same SQLite file as the analyses, in their own table."""

    def __init__(self, database: Path | str) -> None:
        self._path = str(database)
        with self._connect() as connection:
            connection.executescript(_KEYS_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = sqlite3.connect(self._path, isolation_level=None)
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database {self._path}: {exc}") from exc
        try:
            connection.row_factory = sqlite3.Row
            yield connection
        except sqlite3.Error as exc:
            raise StorageError(f"key store operation failed: {exc}") from exc
        finally:
            connection.close()

    def create(self, name: str, role: Role) -> tuple[KeyRecord, str]:
        """Returns the record and the full key. The key is shown once, never stored."""
        if not name.strip():
            raise ConfigurationError(
                "a key needs a name, for example the person or service using it"
            )
        key_id = secrets.token_hex(6)
        secret = secrets.token_urlsafe(32)
        created = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO api_keys (key_id, name, role, secret_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (key_id, name.strip(), role.value, _hash(secret), created),
            )
        record = KeyRecord(key_id, name.strip(), role, created, None)
        return record, f"{KEY_PREFIX}_{key_id}_{secret}"

    def list(self) -> list[KeyRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT key_id, name, role, created_at, revoked_at "
                "FROM api_keys ORDER BY created_at"
            ).fetchall()
        return [
            KeyRecord(r["key_id"], r["name"], Role(r["role"]), r["created_at"], r["revoked_at"])
            for r in rows
        ]

    def revoke(self, key_id: str) -> bool:
        revoked = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE key_id = ? AND revoked_at IS NULL",
                (revoked, key_id),
            )
        return cursor.rowcount == 1

    def authenticate(self, presented: str) -> Principal | None:
        parsed = parse_key(presented)
        if parsed is None:
            return None
        key_id, secret = parsed
        with self._connect() as connection:
            row = connection.execute(
                "SELECT name, role, secret_hash, revoked_at FROM api_keys WHERE key_id = ?",
                (key_id,),
            ).fetchone()
        # Compare even when the id is unknown, so a miss and a wrong secret take
        # the same time and the response does not reveal which ids exist.
        expected = row["secret_hash"] if row else _hash("")
        matches = hmac.compare_digest(expected, _hash(secret))
        if row is None or not matches or row["revoked_at"] is not None:
            return None
        return Principal(key_id, row["name"], Role(row["role"]))


class FailureLimiter:
    """Slows down key guessing: too many failures from one client -> 429 for a while.

    In memory, per process; it resets on restart. That is enough against online
    guessing of a 256-bit secret, which is hopeless anyway, and its real job is
    to keep a misconfigured script from hammering the API with a wrong key.
    """

    def __init__(self, max_failures: int = 10, window_seconds: float = 60.0) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = {}

    def _recent(self, client: str, now: float) -> deque[float]:
        times = self._failures.setdefault(client, deque())
        while times and now - times[0] > self.window:
            times.popleft()
        return times

    def blocked(self, client: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return len(self._recent(client, now)) >= self.max_failures

    def record_failure(self, client: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self._recent(client, now).append(now)
        if len(self._failures) > 10_000:
            # Bounded memory if someone rotates source addresses.
            self._failures.pop(next(iter(self._failures)))


def presented_key(authorization: str | None, x_api_key: str | None) -> str | None:
    if x_api_key:
        return x_api_key
    if authorization and authorization[:7].lower() == "bearer ":
        return authorization[7:].strip()
    return None


#: Paths that never need a key: liveness for container health checks, the
#: panel's own files (the panel then asks for a key), and the API schema.
PUBLIC_PATHS = ("/api/v1/health", "/dashboard", "/static/", "/docs", "/redoc", "/openapi.json")


def is_public(path: str) -> bool:
    return path == "/" or any(
        path == p or (p.endswith("/") and path.startswith(p)) for p in PUBLIC_PATHS
    )


def required_role(method: str) -> Role:
    """The least role for a request; the override check happens in the endpoint."""
    # By method, not by a list of paths: a write endpoint added later is then
    # closed to viewers by default instead of open until someone remembers it.
    return Role.VIEWER if method in ("GET", "HEAD", "OPTIONS") else Role.ANALYST
