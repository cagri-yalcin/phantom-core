"""Shared fixtures.

Every test gets its own database file. Nothing is shared between tests, so a
failure is never caused by another test's leftovers.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from phantom_core.domain.models import Event
from phantom_core.persist.sqlite import SqliteAnalysisRepository

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"
BASE_TIME = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def settings() -> dict[str, Any]:
    """The shipped default configuration, loaded fresh for each test."""
    return yaml.safe_load((REPO_ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "phantom.db"


@pytest.fixture
def repository(database: Path) -> Iterator[SqliteAnalysisRepository]:
    repo = SqliteAnalysisRepository(database)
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
