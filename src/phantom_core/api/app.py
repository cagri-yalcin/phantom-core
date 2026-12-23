"""FastAPI application.

The API is a thin adapter: it validates the request, hands work to the queue and
reads results back through the repository port. No detection logic lives here.

Error mapping is deliberate. A plugin failure is *not* an HTTP error: the
analysis completed, and one broken rule must not hide the findings of every
other rule. It appears in the response body under ``plugin_runs``.
"""

from __future__ import annotations

import contextlib
import json
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from phantom_core import CODE_VERSION
from phantom_core.api.auth import (
    FailureLimiter,
    KeyStore,
    Principal,
    RefusalBudget,
    Role,
    is_public,
    presented_key,
    required_role,
)
from phantom_core.api.jobs import AsyncioJobQueue
from phantom_core.api.overrides import OverridePolicy
from phantom_core.api.schemas import (
    AnalysisAccepted,
    AnalysisRequest,
    DecisionRequest,
    ErrorResponse,
)
from phantom_core.api.sources import SourcePolicy
from phantom_core.config import apply_overrides
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.audit import Anchor, visible
from phantom_core.domain.errors import (
    PhantomCoreError,
    RoleForbiddenError,
    RunNotFoundError,
    ValidationError,
)
from phantom_core.domain.models import AnalysisResult, RunMeta, RunStatus, Verdict
from phantom_core.domain.triage import decision_dict
from phantom_core.ingest.readers import source_for
from phantom_core.observability.logging import get_logger
from phantom_core.observability.metrics import CONTENT_TYPE, Metrics
from phantom_core.persist import (
    SCHEMA_VERSION,
    SqlAnalysisRepository,
    open_audit_log,
    open_repository,
)
from phantom_core.plugins.declared import declared_plugins
from phantom_core.report.attack import techniques_for
from phantom_core.report.hints import hints_for
from phantom_core.report.writers import writer_for

_logger = get_logger(__name__)

_STATUS_FOR_ERROR = {
    "VALIDATION_ERROR": 400,
    "RUN_NOT_FOUND": 404,
    "UNSUPPORTED_FORMAT": 415,
    "SOURCE_UNREADABLE": 422,
    "SOURCE_FORBIDDEN": 403,
    "OVERRIDE_NOT_ALLOWED": 400,
    "ROLE_FORBIDDEN": 403,
    "CONFIGURATION_ERROR": 422,
    "STORAGE_ERROR": 503,
    "PLUGIN_ERROR": 500,
    "INTERNAL_ERROR": 500,
}


_KNOWN_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})

STATIC_DIR = Path(__file__).resolve().parent / "static"

#: The panel ships its own script and stylesheet and loads nothing from
#: elsewhere, so the policy can be strict: no inline script, no third-party
#: origin, no framing.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
#: FastAPI's interactive docs load scripts from a CDN, so they keep the
#: framework's own defaults rather than the strict policy above.
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")

#: Host names the API answers to unless configured otherwise. A browser sends
#: the name it typed in the Host header, so a page on another site that points
#: its own DNS name at 127.0.0.1 (DNS rebinding) arrives with that foreign name
#: and is refused here, even though the connection itself is local.
DEFAULT_ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1")


def host_without_port(header: str) -> str:
    """``localhost:8000`` -> ``localhost``; ``[::1]:8000`` -> ``::1``."""
    value = header.strip().lower()
    if value.startswith("["):
        return value[1 : value.find("]")] if "]" in value else value
    if value.count(":") == 1:
        return value.split(":", 1)[0]
    return value


def create_app(
    settings: Mapping[str, Any],
    database: Path | str = "phantom_core.db",
    *,
    allowed_source_dirs: Iterable[Path | str] | None = None,
    allowed_hosts: Iterable[str] | None = None,
    auth_enabled: bool | None = None,
) -> FastAPI:
    # Read once now: a rule with a mistake stops the start, not every analysis.
    declared = declared_plugins(settings)
    repository = open_repository(database)
    repository.initialise()

    api_settings = settings.get("api", {})
    configured_dirs = (
        api_settings.get("allowed_source_dirs", ["data"])
        if isinstance(api_settings, Mapping)
        else ["data"]
    )
    policy = SourcePolicy(
        allowed_source_dirs if allowed_source_dirs is not None else configured_dirs
    )

    configured_hosts = (
        api_settings.get("allowed_hosts", list(DEFAULT_ALLOWED_HOSTS))
        if isinstance(api_settings, Mapping)
        else list(DEFAULT_ALLOWED_HOSTS)
    )
    hosts = frozenset(
        host_without_port(str(h))
        for h in (allowed_hosts if allowed_hosts is not None else configured_hosts)
    )
    any_host = "*" in hosts
    auth_cfg = api_settings.get("auth", {}) if isinstance(api_settings, Mapping) else {}
    if not isinstance(auth_cfg, Mapping):
        auth_cfg = {}
    use_auth = bool(auth_cfg.get("enabled", False)) if auth_enabled is None else auth_enabled
    key_store = KeyStore(database) if use_auth else None
    limiter = FailureLimiter(
        int(auth_cfg.get("max_failures_per_minute", 10)), window_seconds=60.0
    )
    audit = open_audit_log(database)
    refusals = RefusalBudget()

    def who(principal: Principal | None) -> str:
        return f"{principal.name} ({principal.key_id})" if principal else "local"

    def record_refusal(request: Request, reason: str, actor: str, key_id: str | None) -> None:
        left_out = refusals.take()
        if left_out is None:
            return
        detail: dict[str, object] = {
            "reason": reason,
            "client": request.client.host if request.client else "unknown",
        }
        if key_id:
            detail["key_id"] = key_id[:32]
        if left_out:
            detail["not_recorded_before"] = left_out
        try:
            audit.record(
                actor=actor, action="access.refused",
                target=f"{request.method} {request.url.path}", detail=detail,
            )
        except PhantomCoreError:
            # The request stays refused; only the entry is lost, and the log says so.
            _logger.exception("a refused request could not be written to the audit log")

    def admin_only(http: Request) -> None:
        principal = getattr(http.state, "principal", None)
        if principal is not None and not principal.role.allows(Role.ADMIN):
            record_refusal(http, "role too low", who(principal), principal.key_id)
            raise RoleForbiddenError(
                f"the audit log needs the 'admin' role; the key has '{principal.role.value}'"
            )

    overrides_policy = OverridePolicy(
        api_settings.get("allowed_overrides") if isinstance(api_settings, Mapping) else None,
        settings,
    )

    metrics = Metrics(CODE_VERSION)

    def handle(run_id: str, payload: Mapping[str, Any]) -> None:
        started = time.perf_counter()
        error_code = "INTERNAL_ERROR"
        try:
            result = analyse(run_id, payload)
            error_code = ""
        except PhantomCoreError as exc:
            error_code = exc.error_code
            raise
        finally:
            metrics.jobs.inc(status="failed" if error_code else "completed", error_code=error_code)
            metrics.job_seconds.observe(time.perf_counter() - started)
        run = result.run
        metrics.events.inc(run.valid_count, result="valid")
        metrics.events.inc(run.duplicate_count, result="duplicate")
        metrics.events.inc(run.invalid_count, result="invalid")
        for finding in result.findings:
            metrics.findings.inc(
                rule=finding.rule_id, level=finding.risk.level.value if finding.risk else "none"
            )

    def analyse(run_id: str, payload: Mapping[str, Any]) -> AnalysisResult:
        effective = apply_overrides(settings, payload.get("config_overrides") or {})
        reference_raw = payload.get("reference_time")
        reference = (
            datetime.fromisoformat(str(reference_raw).replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
            if reference_raw
            else None
        )
        source = source_for(
            str(payload["format"]),
            str(payload["path"]),
            year=payload.get("year"),
            tz=payload.get("tz"),
        )
        return AnalysisEngine(
            repository,
            on_stage=lambda stage, seconds: metrics.stage_seconds.observe(seconds, stage=stage),
        ).run(source, effective, reference_time=reference, run_id=run_id)

    api_cfg = settings.get("api", {})
    max_workers = int(api_cfg.get("max_workers", 2)) if isinstance(api_cfg, Mapping) else 2
    queue = AsyncioJobQueue(repository, handle, max_workers=max_workers)

    def database_up() -> float:
        try:
            repository.list_runs(1)
        except PhantomCoreError:
            return 0.0
        return 1.0

    metrics.gauge("phantom_core_jobs_waiting", "Jobs in the queue.", lambda: queue.waiting)
    metrics.gauge("phantom_core_jobs_running", "Jobs being worked on.", lambda: queue.running)
    metrics.gauge("phantom_core_job_workers", "Size of the worker pool.", lambda: max_workers)
    metrics.gauge("phantom_core_database_up", "1 when the database answers.", database_up)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await queue.recover_orphans()
        await queue.start()
        try:
            yield
        finally:
            await queue.stop()

    app = FastAPI(
        title="Phantom Core",
        version=CODE_VERSION,
        description="Explainable, reproducible security event analysis.",
        lifespan=lifespan,
        responses={422: {"model": ErrorResponse}},
    )
    app.state.repository = repository
    app.state.queue = queue
    app.state.settings = settings
    app.state.source_policy = policy
    app.state.auth_enabled = use_auth

    explain_cfg = settings.get("explain", {})
    if isinstance(explain_cfg, Mapping) and explain_cfg.get("enabled", False):
        from phantom_core.explain import require_loopback

        # Fail at start-up, not on the first click, if the model is not local.
        require_loopback(str(explain_cfg.get("endpoint", "")))

    def _error(status: int, code: str, message: str, **headers: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={"error_code": code, "message": _sendable(message), "details": None},
            headers=headers or None,
        )

    # Innermost: after the key check, so an attempt without a key is recorded.
    @app.middleware("http")
    async def _no_nul(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # No id holds one. PostgreSQL refuses it, and that looked like a database
        # that is down: anyone could have set off the alarm (AIL-046).
        if "\x00" in request.url.path or "%00" in request.url.query:
            return _error(422, "VALIDATION_ERROR", "the address holds a NUL character")
        return await call_next(request)

    # Registered before the Host check, so it runs after it: a rebound foreign
    # name is refused before any key is even looked at.
    @app.middleware("http")
    async def _authenticate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.principal = None
        path = request.url.path
        if key_store is None or is_public(path):
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        if limiter.blocked(client):
            return _error(
                429, "TOO_MANY_AUTH_FAILURES",
                "too many failed key attempts from this address; wait a minute",
                **{"Retry-After": "60"},
            )
        key = presented_key(
            request.headers.get("authorization"), request.headers.get("x-api-key")
        )
        principal = key_store.authenticate(key) if key else None
        if principal is None:
            limiter.record_failure(client)
            # The key itself is never logged; its public id is, when it parses.
            key_id = key.split("_")[1] if key and key.count("_") >= 2 else None
            _logger.warning(
                "request refused: no valid API key",
                extra={"client": client, "path": path, "key_id": key_id},
            )
            record_refusal(request, "no valid key", "unknown", key_id)
            return _error(
                401, "AUTH_REQUIRED",
                "send a valid API key as 'Authorization: Bearer <key>' or 'X-API-Key'",
                **{"WWW-Authenticate": 'Bearer realm="phantom-core"'},
            )
        needed = required_role(request.method)
        if not principal.role.allows(needed):
            _logger.warning(
                "request refused: role too low",
                extra={"key_id": principal.key_id, "role": principal.role.value, "path": path},
            )
            record_refusal(request, "role too low", who(principal), principal.key_id)
            return _error(
                403, "ROLE_FORBIDDEN",
                f"this needs the '{needed.value}' role; the key has '{principal.role.value}'",
            )
        request.state.principal = principal
        return await call_next(request)

    @app.middleware("http")
    async def _host_allow_list(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # The API has no authentication (REQUIREMENTS section 6), so the Host
        # check is what stops a foreign web page from driving it through DNS
        # rebinding. It runs before routing, so it guards every endpoint.
        host = host_without_port(request.headers.get("host", ""))
        if not any_host and host not in hosts:
            _logger.warning("request refused: host not allowed", extra={"host": host})
            return JSONResponse(
                status_code=400,
                content={
                    "error_code": "HOST_NOT_ALLOWED",
                    "message": (
                        "the Host header is not in api.allowed_hosts; add the name you "
                        "use to reach the API there, or pass --allow-host to serve"
                    ),
                    "details": None,
                },
            )
        return await call_next(request)

    @app.middleware("http")
    async def _security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if not request.url.path.startswith(_DOCS_PATHS):
            for header, value in SECURITY_HEADERS.items():
                response.headers.setdefault(header, value)
        return response

    # Outermost, so that refused requests are counted as well.
    @app.middleware("http")
    async def _measure(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # The template ("/api/v1/analyses/{run_id}"), never the asked path: a
            # scanner trying thousands of addresses must not create as many series.
            route = getattr(request.scope.get("route"), "path", "") or "unmatched"
            method = request.method if request.method in _KNOWN_METHODS else "other"
            metrics.requests.inc(method=method, route=route, status=str(status))
            metrics.request_seconds.observe(time.perf_counter() - started, route=route)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse(url="/dashboard")

    @app.get("/dashboard", include_in_schema=False)
    async def dashboard() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/api/v1/sources")
    async def list_sources() -> dict[str, Any]:
        """Event files the server may read. Feeds the panel's file picker."""
        return {"sources": policy.list_sources()}

    @app.exception_handler(PhantomCoreError)
    async def _domain_error(_: Request, exc: PhantomCoreError) -> JSONResponse:
        return JSONResponse(
            status_code=_STATUS_FOR_ERROR.get(exc.error_code, 500),
            content={
                "error_code": exc.error_code, "message": _sendable(str(exc)), "details": None,
            },
        )

    # The framework has answers of its own. They keep the same contract (FR-7.6).
    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Where and why, without repeating what was sent: it can be megabytes.
        problems = [
            {"where": visible(".".join(str(part) for part in p["loc"])), "why": visible(p["msg"])}
            for p in exc.errors()[:20]
        ]
        first = problems[0] if problems else {"where": "request", "why": "not valid"}
        return JSONResponse(
            status_code=422,
            content={
                "error_code": "VALIDATION_ERROR",
                "message": f"{first['where']}: {first['why']}",
                "details": {"problems": problems},
            },
        )

    @app.exception_handler(HTTPException)
    async def _framework_error(_: Request, exc: HTTPException) -> JSONResponse:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(
            exc.status_code, "VALIDATION_ERROR" if exc.status_code < 500 else "INTERNAL_ERROR"
        )
        return _error(exc.status_code, code, str(exc.detail), **dict(exc.headers or {}))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        # The reason goes to the log and not to the caller.
        _logger.error(
            "unexpected error in a request",
            extra={"path": visible(request.url.path), "error": type(exc).__name__},
        )
        return _error(500, "INTERNAL_ERROR", "an unexpected error; the log of the server says more")

    @app.get("/api/v1/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "schema_version": SCHEMA_VERSION,
            "code_version": CODE_VERSION,
            # Tells the panel whether to ask for a key. Says nothing about keys.
            "auth": "api_key" if use_auth else "none",
        }

    # A plain function, so Starlette runs it in a thread: it asks the database.
    @app.get("/metrics", include_in_schema=False)
    def prometheus() -> Response:
        """Numbers about the service (ADR-19). Needs a key like every other result."""
        return Response(content=metrics.render(), headers={"Content-Type": CONTENT_TYPE})

    @app.get("/api/v1/whoami")
    async def whoami(http: Request) -> dict[str, Any]:
        principal = getattr(http.state, "principal", None)
        if principal is None:
            return {"auth": "none", "role": Role.ADMIN.value}
        return {
            "auth": "api_key",
            "key_id": principal.key_id,
            "name": principal.name,
            "role": principal.role.value,
        }

    @app.post("/api/v1/analyses", status_code=202, response_model=AnalysisAccepted)
    async def start_analysis(request: AnalysisRequest, http: Request) -> AnalysisAccepted:
        principal = getattr(http.state, "principal", None)
        if (
            request.config_overrides
            and principal is not None
            and not principal.role.allows(Role.ADMIN)
        ):
            # Overrides change what a score means; see api/auth.py.
            record_refusal(
                http, "config_overrides without admin", who(principal), principal.key_id
            )
            raise RoleForbiddenError(
                "config_overrides needs the 'admin' role; "
                f"the key has '{principal.role.value}'"
            )
        overrides_policy.check(request.config_overrides)
        path = policy.resolve(request.source.path)

        run_id = f"job-{uuid.uuid4().hex[:12]}"
        # Before the job, not after: what cannot be recorded is not started.
        audit.record(
            actor=who(principal), action="analysis.requested", target=run_id,
            detail={"source": visible(str(path)), "config_overrides": request.config_overrides},
        )
        await queue.submit(
            run_id,
            {
                "path": str(path),
                "format": request.source.type,
                "year": request.source.year,
                "tz": request.source.tz,
                "config_overrides": request.config_overrides,
                "reference_time": request.reference_time,
            },
        )
        _logger.info(
            "analysis queued",
            extra={
                "run_id": run_id,
                "path": str(path),
                "requested_by": principal.key_id if principal else None,
            },
        )
        return AnalysisAccepted(run_id=run_id, status=RunStatus.QUEUED.value)

    @app.get("/api/v1/analyses/{run_id}")
    async def get_analysis(run_id: str) -> dict[str, Any]:
        run = repository.get_run(run_id)
        if run is not None:
            return _run_payload(run)
        # Accepted but not yet run, or failed before the data was read.
        job = repository.get_job(run_id)
        if job is None:
            raise RunNotFoundError(f"no run with id '{run_id}'")
        return {
            "run_id": run_id,
            "status": job["status"],
            "submitted_at": job["submitted_at"],
            "created_at": None,
            "reference_time": None,
            "counts": None,
            "fingerprint": None,
            "error_code": job["error_code"],
            "error_message": job["error_message"],
        }

    @app.get("/api/v1/analyses/{run_id}/findings")
    async def get_findings(
        run_id: str,
        min_score: float = Query(default=0.0, ge=0.0, le=100.0),
        level: str | None = Query(default=None),
    ) -> dict[str, Any]:
        _require_run(repository, run_id)
        run_id = repository.resolve_run_id(run_id)
        findings = repository.get_findings(run_id)
        selected = [
            f
            for f in findings
            if f.risk
            and f.risk.score >= min_score
            and (level is None or f.risk.level.value == level)
        ]
        decisions = repository.current_decisions(run_id)
        # From every finding, not the filtered ones: a hint depends on the others.
        hints = hints_for(findings)
        return {
            "run_id": run_id,
            "count": len(selected),
            "findings": [
                {
                    "finding_id": f.finding_id,
                    # Beside the score, never inside it (ADR-15).
                    "decision": (
                        decision_dict(decisions[f.finding_id])
                        if f.finding_id in decisions
                        else None
                    ),
                    "rule_id": f.rule_id,
                    "plugin": f.plugin,
                    "title": f.title,
                    "incident_id": f.incident_id,
                    "evidence": list(f.evidence),
                    "attack": [t.as_dict() for t in techniques_for(f.rule_id)],
                    "hint": hints[f.finding_id].as_dict() if f.finding_id in hints else None,
                    "score": f.risk.score if f.risk else None,
                    "level": f.risk.level.value if f.risk else None,
                    "contributions": [
                        {
                            "name": c.name,
                            "value": c.value,
                            "weight": c.weight,
                            "inputs": dict(c.inputs),
                            "reason": c.reason,
                        }
                        for c in (f.risk.contributions if f.risk else ())
                    ],
                }
                for f in selected
            ],
        }

    @app.get("/api/v1/analyses/{run_id}/findings/{finding_id}/explanation")
    async def explain_finding(run_id: str, finding_id: str) -> dict[str, Any]:
        """Plain-language explanation (ADR-14). Never changes the score."""
        from starlette.concurrency import run_in_threadpool

        from phantom_core.explain import explain

        _require_run(repository, run_id)
        resolved = repository.resolve_run_id(run_id)
        finding = next(
            (f for f in repository.get_findings(resolved) if f.finding_id == finding_id), None
        )
        if finding is None:
            raise RunNotFoundError(f"no finding {finding_id} in run {run_id}")
        # A local model can take seconds; keep the event loop free meanwhile.
        explanation = await run_in_threadpool(explain, finding, settings)
        return {"run_id": resolved, "finding_id": finding_id, **explanation.as_dict()}

    @app.get("/api/v1/analyses/{run_id}/findings/{finding_id}/evidence")
    async def get_evidence(
        run_id: str, finding_id: str, limit: int = Query(default=200, ge=1, le=1000)
    ) -> dict[str, Any]:
        """The evidence events themselves, in time order, not only their ids."""
        _require_run(repository, run_id)
        total, events = repository.get_evidence(
            repository.resolve_run_id(run_id), finding_id, limit
        )
        return {
            "finding_id": finding_id,
            "total": total,
            "truncated": total > len(events),
            "events": [
                {
                    "event_id": e.event_id,
                    "timestamp": e.timestamp.isoformat(),
                    "source": e.source,
                    "asset_id": e.asset_id,
                    "event_type": e.event_type,
                    "severity": e.severity,
                    "actor": e.actor,
                }
                for e in events
            ],
        }

    @app.post("/api/v1/analyses/{run_id}/findings/{finding_id}/decisions", status_code=201)
    async def add_decision(
        run_id: str, finding_id: str, request: DecisionRequest, http: Request
    ) -> dict[str, Any]:
        """Record an analyst decision (ADR-15). Never changes the score."""
        _require_run(repository, run_id)
        principal = getattr(http.state, "principal", None)
        decision = repository.add_decision(
            repository.resolve_run_id(run_id),
            finding_id,
            Verdict(request.verdict),
            note=request.note,
            # From the key, never from the request: the history must not lie.
            decided_by=who(principal),
            decided_at=datetime.now(timezone.utc),
        )
        return {"finding_id": finding_id, **decision_dict(decision)}

    @app.get("/api/v1/analyses/{run_id}/findings/{finding_id}/decisions")
    async def decision_history(run_id: str, finding_id: str) -> dict[str, Any]:
        _require_run(repository, run_id)
        history = repository.decision_history(repository.resolve_run_id(run_id), finding_id)
        return {"finding_id": finding_id, "decisions": [decision_dict(d) for d in history]}

    @app.get("/api/v1/triage/summary")
    async def triage_summary() -> dict[str, Any]:
        """Analyst-observed precision per rule, over decided findings only."""
        return {
            "rules": [
                {
                    "rule_id": r.rule_id,
                    "confirmed": r.confirmed,
                    "false_positive": r.false_positive,
                    "precision": r.precision,
                }
                for r in repository.triage_summary()
            ]
        }

    @app.get("/api/v1/audit")
    async def audit_entries(
        http: Request,
        limit: int = Query(50, ge=1, le=500),
        before: int | None = Query(None, ge=1, le=2**63 - 1),
        action: str | None = Query(None, max_length=40),
    ) -> dict[str, Any]:
        """Who did what, newest first (ADR-20). Admin only."""
        admin_only(http)
        return {
            "entries": [
                {**asdict(entry), "detail": json.loads(entry.detail)}
                for entry in audit.entries(limit, before=before, action=action)
            ]
        }

    @app.get("/api/v1/audit/verify")
    async def verify_audit(http: Request, anchor: str | None = None) -> dict[str, Any]:
        """Is the chain unbroken, and does it still hold the entry of the anchor?"""
        admin_only(http)
        try:
            expected = Anchor.parse(anchor) if anchor else None
        except ValueError as exc:
            raise ValidationError(str(exc)) from None
        check = audit.verify(expected)
        return {
            "intact": check.intact,
            "entries": check.entries,
            "head": str(check.head) if check.head else None,
            "problem": check.problem,
        }

    @app.get("/api/v1/analyses/{run_id}/incidents")
    async def get_incidents(run_id: str) -> dict[str, Any]:
        _require_run(repository, run_id)
        run_id = repository.resolve_run_id(run_id)
        incidents = repository.get_incidents(run_id)
        return {
            "run_id": run_id,
            "count": len(incidents),
            "incidents": [
                {
                    "incident_id": i.incident_id,
                    "actors": sorted(i.actors),
                    "assets": sorted(i.assets),
                    "started_at": i.started_at.isoformat(),
                    "ended_at": i.ended_at.isoformat(),
                    "stages": [s.value for s in i.stages],
                    "event_ids": list(i.event_ids),
                }
                for i in incidents
            ],
        }

    @app.get("/api/v1/analyses/{run_id}/report")
    async def get_report(
        run_id: str,
        report_format: str = Query(default="json", alias="format"),
    ) -> Any:
        run = _require_run(repository, run_id)
        run_id = repository.resolve_run_id(run_id)
        result = AnalysisResult(
            run=run,
            ingest=repository.get_ingest_summary(run_id)
            or _empty_ingest(),
            incidents=repository.get_incidents(run_id),
            findings=repository.get_findings(run_id),
            plugin_runs=repository.get_plugin_runs(run_id),
        )
        if report_format.lower() == "pdf":
            from phantom_core.report.pdf import render_pdf

            return Response(
                content=render_pdf(result),
                media_type="application/pdf",
                headers={
                    "Content-Disposition": f'attachment; filename="{run_id}.pdf"',
                },
            )
        body = writer_for(report_format).write(result)
        if report_format.lower() == "csv":
            return PlainTextResponse(body, media_type="text/csv")
        return JSONResponse(content=_as_json(body))

    @app.get("/api/v1/runs")
    async def list_runs(limit: int = Query(default=20, ge=1, le=500)) -> dict[str, Any]:
        return {"runs": [_run_payload(r) for r in repository.list_runs(limit)]}

    @app.get("/api/v1/runs/diff")
    async def diff_runs(a: str, b: str) -> dict[str, Any]:
        run_a = _require_run(repository, a)
        run_b = _require_run(repository, b)
        findings_a = {f.finding_id: f for f in repository.get_findings(run_a.run_id)}
        findings_b = {f.finding_id: f for f in repository.get_findings(run_b.run_id)}
        changed: list[dict[str, Any]] = []
        for finding_id in sorted(set(findings_a) & set(findings_b)):
            before, after = findings_a[finding_id], findings_b[finding_id]
            if before.risk is None or after.risk is None:
                continue
            if before.risk.score == after.risk.score:
                continue
            changed.append(
                {
                    "finding_id": finding_id,
                    "rule_id": after.rule_id,
                    "score_before": before.risk.score,
                    "score_after": after.risk.score,
                }
            )
        return {
            "run_a": a,
            "run_b": b,
            "fingerprint_differs_in": list(run_a.fingerprint.differences(run_b.fingerprint)),
            "added": sorted(set(findings_b) - set(findings_a)),
            "removed": sorted(set(findings_a) - set(findings_b)),
            "changed": changed,
        }

    @app.get("/api/v1/plugins")
    async def list_plugins() -> dict[str, Any]:
        from phantom_core.plugins.manager import discover_plugins

        registry = discover_plugins()
        return {
            "plugins": [
                {
                    "plugin_id": plugin_id,
                    "version": getattr(factory, "version", "?"),
                    "rule_ids": list(getattr(factory, "rule_ids", ())),
                }
                for plugin_id, factory in sorted(registry.items())
            ]
            + [
                {
                    "plugin_id": rule.plugin_id,
                    "version": rule.version,
                    "rule_ids": list(rule.rule_ids),
                    "title": rule.rule.title,
                }
                for rule in declared
            ]
        }

    return app


def _sendable(text: str) -> str:
    """JSON answers are UTF-8, and half a surrogate pair from a request is not."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def _require_run(repository: SqlAnalysisRepository, run_id: str) -> RunMeta:
    run = repository.get_run(run_id)
    if run is None:
        raise RunNotFoundError(f"no run with id '{run_id}'")
    return run


def _run_payload(run: RunMeta) -> dict[str, Any]:
    return {
        "run_id": run.run_id,
        "status": run.status.value,
        "created_at": run.created_at.isoformat(),
        "reference_time": run.reference_time.isoformat() if run.reference_time else None,
        "counts": {
            "valid": run.valid_count,
            "duplicate": run.duplicate_count,
            "invalid": run.invalid_count,
        },
        "fingerprint": {
            "value": run.fingerprint.value,
            "data_hash": run.fingerprint.data_hash,
            "config_hash": run.fingerprint.config_hash,
            "ruleset_version": run.fingerprint.ruleset_version,
            "code_version": run.fingerprint.code_version,
            "baseline_state": run.fingerprint.baseline_state,
        },
        "error_code": run.error_code,
        "error_message": run.error_message,
    }


def _empty_ingest() -> Any:
    from phantom_core.domain.models import IngestResult

    return IngestResult(events=(), duplicates=(), rejected=(), total_records=0)


def _as_json(body: str) -> Any:
    import json

    return json.loads(body)
