"""Shared fixtures.

Every test gets its own database: a file, or, when PHANTOM_TEST_POSTGRES holds the
URL of a server, a database created on it. The same tests then prove both.
Nothing is shared between tests, so a failure is never caused by another test's
leftovers.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest
import yaml

from phantom_core.domain.models import Event
from phantom_core.persist import SqlAnalysisRepository, open_repository

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"
BASE_TIME = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def settings() -> dict[str, Any]:
    """The shipped default configuration, loaded fresh for each test."""
    return yaml.safe_load((REPO_ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))


POSTGRES = os.environ.get("PHANTOM_TEST_POSTGRES", "")


@pytest.fixture
def postgres_url() -> Iterator[str]:
    """A fresh database whose own text order is Turkish, unlike SQLite's.

    A server's language must not decide the order of findings. With a "C" server
    a missing COLLATE in the schema would pass every test.
    """
    if not POSTGRES:
        pytest.skip("PHANTOM_TEST_POSTGRES is not set")
    import psycopg

    name = f"phantom_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(POSTGRES, autocommit=True) as admin:
        admin.execute(
            f"CREATE DATABASE {name} TEMPLATE template0 ENCODING 'UTF8' "
            "LOCALE_PROVIDER icu ICU_LOCALE 'tr-TR' LOCALE 'C.UTF-8'"
        )
        yield urlunsplit(urlsplit(POSTGRES)._replace(path=f"/{name}"))
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def sqlite_database(tmp_path: Path) -> Path:
    return tmp_path / "phantom.db"


@pytest.fixture
def database(request: pytest.FixtureRequest) -> Path | str:
    """The store under test; see the module docstring."""
    return request.getfixturevalue("postgres_url" if POSTGRES else "sqlite_database")


@pytest.fixture
def repository(database: Path | str) -> Iterator[SqlAnalysisRepository]:
    repo = open_repository(database)
    repo.initialise()
    yield repo


@pytest.fixture
def acceptance_csv() -> Path:
    return SAMPLES / "acceptance.csv"


@pytest.fixture
def acceptance_json() -> Path:
    return SAMPLES / "acceptance.json"


def make_event(
    event_id: str,
    *,
    minutes: float = 0,
    seconds: float = 0,
    source: str = "auth",
    asset_id: str = "LAB-01",
    event_type: str = "login_failed",
    severity: int = 2,
    actor: str = "u1",
) -> Event:
    """Build an event at ``BASE_TIME`` plus an offset. Keeps tests readable."""
    return Event(
        event_id=event_id,
        timestamp=BASE_TIME + timedelta(minutes=minutes, seconds=seconds),
        source=source,
        asset_id=asset_id,
        event_type=event_type,
        severity=severity,
        actor=actor,
    )
