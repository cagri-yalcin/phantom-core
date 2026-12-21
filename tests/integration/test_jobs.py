"""Job state is persisted from submission (AIL-028).

Before the jobs table, a job only became visible once the engine had read the
data and written a run row. Until then ``GET /analyses/{id}`` said 404 for an id
the API had just handed out, a job that failed before that point stayed 404
forever, and a queued job was lost without a trace on restart.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from phantom_core.api.jobs import AsyncioJobQueue
from phantom_core.domain.errors import SourceUnreadableError
from phantom_core.domain.models import RunStatus
from phantom_core.persist.sqlite import SqliteAnalysisRepository

pytestmark = pytest.mark.integration


@pytest.fixture
def repository(database: Path) -> SqliteAnalysisRepository:
    repo = SqliteAnalysisRepository(database)
    repo.initialise()
    return repo


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_a_job_is_visible_as_queued_before_any_worker_runs(
    repository: SqliteAnalysisRepository,
) -> None:
    async def scenario() -> None:
        queue = AsyncioJobQueue(repository, lambda _id, _p: None)
        await queue.submit("job-1", {})  # no worker started
        job = repository.get_job("job-1")
        assert job is not None and job["status"] == RunStatus.QUEUED.value

    _run(scenario())


def test_a_job_that_fails_before_the_data_is_read_reports_why(
    repository: SqliteAnalysisRepository,
) -> None:
    def handler(_run_id: str, _payload: Mapping[str, Any]) -> None:
        raise SourceUnreadableError("cannot open events.csv: permission denied")

    async def scenario() -> None:
        queue = AsyncioJobQueue(repository, handler, max_workers=1)
        await queue.start()
        await queue.submit("job-2", {})
        await queue.join()
        await queue.stop()

    _run(scenario())
    job = repository.get_job("job-2")
    assert job is not None
    assert job["status"] == RunStatus.FAILED.value
    assert job["error_code"] == "SOURCE_UNREADABLE"
    assert "permission denied" in str(job["error_message"])


def test_a_finished_job_is_marked_completed(repository: SqliteAnalysisRepository) -> None:
    async def scenario() -> None:
        queue = AsyncioJobQueue(repository, lambda _id, _p: None, max_workers=1)
        await queue.start()
        await queue.submit("job-3", {})
        await queue.join()
        await queue.stop()

    _run(scenario())
    assert repository.get_job("job-3")["status"] == RunStatus.COMPLETED.value  # type: ignore[index]


def test_jobs_left_queued_by_a_restart_are_failed_not_forgotten(
    repository: SqliteAnalysisRepository,
) -> None:
    repository.create_job("job-4", "2026-12-21T10:00:00+00:00")
    assert repository.reset_orphaned_runs() == 0  # counts runs; jobs are reset too
    job = repository.get_job("job-4")
    assert job is not None and job["status"] == RunStatus.FAILED.value
    assert "submit it again" in str(job["error_message"])


def test_the_api_answers_for_a_job_the_moment_it_hands_out_the_id(
    settings: dict[str, Any], database: Path, acceptance_csv: Path
) -> None:
    from fastapi.testclient import TestClient

    from phantom_core.api.app import create_app
    from tests.conftest import SAMPLES

    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(app, base_url="http://127.0.0.1") as client:
        run_id = client.post(
            "/api/v1/analyses", json={"source": {"type": "csv", "path": str(acceptance_csv)}}
        ).json()["run_id"]
        response = client.get(f"/api/v1/analyses/{run_id}")
        assert response.status_code == 200
        assert response.json()["status"] in ("queued", "running", "completed")
