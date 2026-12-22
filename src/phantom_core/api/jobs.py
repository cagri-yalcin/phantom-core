"""In-process asynchronous job queue (ADR-3).

An ``asyncio.Queue`` with a small pool of worker tasks. Job state lives in the
database, not in memory, so a restart does not lose a run: whatever was left
``queued`` or ``running`` is marked failed on start-up instead of hanging
forever in a status nobody will ever update.

A broker (Celery, RQ) was rejected because the requirement is "do not block the
request", not "scale out", and an external service would break the three-command
install (NFR-4).
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any

from phantom_core.domain.errors import PhantomCoreError
from phantom_core.domain.models import RunStatus
from phantom_core.observability.logging import get_logger
from phantom_core.ports import AnalysisRepository

_logger = get_logger(__name__)

JobHandler = Callable[[str, Mapping[str, Any]], None]


class AsyncioJobQueue:
    """Runs analysis jobs off the request path, bounded by ``max_workers``."""

    def __init__(
        self,
        repository: AnalysisRepository,
        handler: JobHandler,
        *,
        max_workers: int = 2,
    ) -> None:
        self._repository = repository
        self._handler = handler
        self._max_workers = max(1, max_workers)
        self._queue: asyncio.Queue[tuple[str, Mapping[str, Any]]] = asyncio.Queue()
        self._workers: list[asyncio.Task[None]] = []
        self._running = 0

    @property
    def waiting(self) -> int:
        return self._queue.qsize()

    @property
    def running(self) -> int:
        return self._running

    async def start(self) -> None:
        if self._workers:
            return
        for index in range(self._max_workers):
            self._workers.append(
                asyncio.create_task(self._worker(index), name=f"pc-worker-{index}")
            )

    async def stop(self) -> None:
        for task in self._workers:
            task.cancel()
        for task in self._workers:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._workers.clear()

    async def submit(self, run_id: str, payload: Mapping[str, Any]) -> None:
        create = getattr(self._repository, "create_job", None)
        if callable(create):
            # Persist before queueing, so the job is visible the moment the
            # caller gets its id, and a restart can account for it.
            create(run_id, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        await self._queue.put((run_id, dict(payload)))

    def _job(self, run_id: str, status: RunStatus, **error: str) -> None:
        update = getattr(self._repository, "update_job", None)
        if callable(update):
            with contextlib.suppress(Exception):
                update(run_id, status, **error)

    async def join(self) -> None:
        """Wait until the queue drains. Used by tests, not by request handlers."""
        await self._queue.join()

    async def recover_orphans(self) -> int:
        reset = getattr(self._repository, "reset_orphaned_runs", None)
        if not callable(reset):
            return 0
        count = int(reset())
        if count:
            _logger.warning("marked interrupted runs as failed", extra={"count": count})
        return count

    async def _worker(self, index: int) -> None:
        while True:
            run_id, payload = await self._queue.get()
            self._running += 1
            try:
                # The handler is synchronous and CPU-bound; a thread keeps
                # the event loop answering status polls while it runs.
                self._job(run_id, RunStatus.RUNNING)
                await asyncio.to_thread(self._handler, run_id, payload)
                self._job(run_id, RunStatus.COMPLETED)
            except PhantomCoreError as exc:
                _logger.error(
                    "analysis job failed",
                    extra={"run_id": run_id, "worker": index, "error_code": exc.error_code},
                )
                self._fail(run_id, exc.error_code, str(exc))
            except asyncio.CancelledError:
                # ``finally`` already calls task_done(); doing it here as well
                # raises "task_done() called too many times" on shutdown.
                raise
            except Exception as exc:  # noqa: BLE001 - a worker must never die silently
                _logger.exception("analysis job crashed", extra={"run_id": run_id})
                self._fail(run_id, "INTERNAL_ERROR", f"{type(exc).__name__}: {exc}")
            finally:
                self._running -= 1
                self._queue.task_done()

    def _fail(self, run_id: str, error_code: str, message: str) -> None:
        self._job(run_id, RunStatus.FAILED, error_code=error_code, error_message=message)
        with contextlib.suppress(Exception):
            self._repository.update_run_status(
                run_id, RunStatus.FAILED, error_code=error_code, error_message=message
            )
