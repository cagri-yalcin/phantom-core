"""The analysis engine: the only place that knows the order of the pipeline.

Ingest -> validate -> plugins -> correlate -> risk -> persist. The engine holds
no infrastructure of its own; everything it touches arrives through a port, so
it can be driven by the CLI, by the API worker or by a test with in-memory
fakes.

Failure policy, in one place so it is auditable:

* an unreadable source or a storage failure fails the run;
* an invalid record is rejected and reported, the run continues;
* a plugin exception is recorded against that plugin, the run continues.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone

from phantom_core import CODE_VERSION
from phantom_core.correlate.graph import GraphCorrelator, reference_time_of
from phantom_core.domain.errors import PhantomCoreError, StorageError
from phantom_core.domain.models import (
    AnalysisResult,
    Event,
    Finding,
    Fingerprint,
    Incident,
    IngestResult,
    RunMeta,
    RunStatus,
)
from phantom_core.ingest.collector import DataCollector, canonical_data_hash, config_hash
from phantom_core.observability.logging import get_logger
from phantom_core.plugins.manager import PluginManager
from phantom_core.ports import (
    AnalysisContext,
    AnalysisRepository,
    Correlator,
    EventSource,
    RiskModel,
)
from phantom_core.risk.model import ExplainableRiskModel

_logger = get_logger(__name__)


class AnalysisEngine:
    """Runs one analysis end to end."""

    def __init__(
        self,
        repository: AnalysisRepository,
        *,
        plugin_manager: PluginManager | None = None,
        correlator: Correlator | None = None,
        risk_model: RiskModel | None = None,
        collector: DataCollector | None = None,
        on_stage: Callable[[str, float], None] | None = None,
    ) -> None:
        self._repository = repository
        self._plugins = plugin_manager or PluginManager()
        self._correlator = correlator or GraphCorrelator()
        self._explicit_risk_model = risk_model
        self._risk: RiskModel = risk_model or ExplainableRiskModel()
        self._collector = collector
        self._logger = _logger
        self._on_stage = on_stage

    # ------------------------------------------------------------------ api

    def run(
        self,
        source: EventSource,
        settings: Mapping[str, object],
        *,
        reference_time: datetime | None = None,
        run_id: str | None = None,
    ) -> AnalysisResult:
        """Execute the pipeline. Raises only for failures that end the run."""
        collector = self._collector or DataCollector(
            reject_unknown_event_type=bool(
                _nested(settings, "ingest.reject_unknown_event_type", False)
            )
        )
        plugins = self._plugins.select(settings)
        ruleset_version = _ruleset_version(settings, plugins)

        # Baseline learning is opt-in. Enabled, scoring reads stored state, so a
        # run stops being a pure function of its inputs unless that state is part
        # of the fingerprint. Disabled, the baseline contribution is a declared
        # zero and re-runs are byte-identical (AC-6). See ADR-7.
        baseline_enabled = bool(_nested(settings, "risk.baseline.enabled", False))
        if self._explicit_risk_model is None:
            self._risk = ExplainableRiskModel(
                self._repository.baseline_for if baseline_enabled else None
            )
        baseline_state = (
            _baseline_state(self._repository) if baseline_enabled else "disabled"
        )

        with self._timed("ingest"):
            ingest = collector.collect(source)
        reference = reference_time or (
            reference_time_of(ingest.events)
            if ingest.events
            else datetime.now(tz=timezone.utc)
        )

        fingerprint = Fingerprint(
            data_hash=canonical_data_hash(ingest.events),
            config_hash=config_hash(settings),
            ruleset_version=ruleset_version,
            code_version=CODE_VERSION,
            baseline_state=baseline_state,
        )

        # An identical fingerprint means an identical analysis, so the run row is
        # reused instead of duplicated (FR-5.3). A caller-supplied id is treated
        # as a preference, not an override: honouring it would create a second row
        # for the same analysis and break AC-6. The supplied id is kept as an
        # alias so a queued job can still be polled by the id it was given.
        existing = self._repository.find_run_by_fingerprint(fingerprint.value)
        if existing is not None:
            resolved_run_id = existing.run_id
            self._logger.info(
                "reusing run for identical fingerprint",
                extra={"run_id": resolved_run_id, "fingerprint": fingerprint.value},
            )
        else:
            resolved_run_id = run_id or f"run-{uuid.uuid4().hex[:12]}"
        run = RunMeta(
            run_id=resolved_run_id,
            fingerprint=fingerprint,
            created_at=existing.created_at if existing else datetime.now(tz=timezone.utc),
            status=RunStatus.RUNNING,
            reference_time=reference,
            valid_count=ingest.valid_count,
            duplicate_count=ingest.duplicate_count,
            invalid_count=ingest.invalid_count,
        )
        run = self._repository.create_run(run)
        resolved_run_id = run.run_id

        # Recorded after the run row exists, so the alias never points at a
        # missing row and is never collected by a cascade.
        if run_id and run_id != resolved_run_id:
            alias = getattr(self._repository, "add_run_alias", None)
            if callable(alias):
                alias(run_id, resolved_run_id)

        try:
            result = self._analyse(run, ingest, plugins, settings, reference)
        except StorageError:
            raise
        except PhantomCoreError as exc:
            self._fail(run, exc.error_code, str(exc))
            raise
        except Exception as exc:  # noqa: BLE001 - must not leave a run stuck as running
            self._fail(run, "INTERNAL_ERROR", f"{type(exc).__name__}: {exc}")
            raise

        with self._timed("save"):
            self._repository.save_result(result)
        if baseline_enabled:
            self._update_baselines(result)
        self._logger.info(
            "analysis completed",
            extra={
                "run_id": run.run_id,
                "valid": ingest.valid_count,
                "duplicates": ingest.duplicate_count,
                "invalid": ingest.invalid_count,
                "findings": len(result.findings),
            },
        )
        return result

    def _fail(self, run: RunMeta, code: str, message: str) -> None:
        # The repetition of a finished analysis failed; what the first one found
        # is still stored and still true. The caller gets the error either way.
        if run.status is not RunStatus.COMPLETED:
            self._repository.update_run_status(
                run.run_id, RunStatus.FAILED, error_code=code, error_message=message
            )

    def evaluate(
        self,
        ingest: IngestResult,
        settings: Mapping[str, object],
        *,
        reference_time: datetime | None = None,
    ) -> AnalysisResult:
        """Analyse events that are already read, and store nothing.

        For asking "what if" many times over one input (``core.sensitivity``).
        Same plugins, correlation and scoring as :meth:`run`; the learned
        baseline is left out, because a hypothetical run must not depend on when
        it is asked.
        """
        plugins = self._plugins.select(settings)
        if self._explicit_risk_model is None:
            self._risk = ExplainableRiskModel(None)
        reference = reference_time or (
            reference_time_of(ingest.events)
            if ingest.events
            else datetime.now(tz=timezone.utc)
        )
        run = RunMeta(
            run_id="hypothetical",
            fingerprint=Fingerprint(
                data_hash=canonical_data_hash(ingest.events),
                config_hash=config_hash(settings),
                ruleset_version=_ruleset_version(settings, plugins),
                code_version=CODE_VERSION,
                baseline_state="disabled",
            ),
            created_at=reference,
            status=RunStatus.RUNNING,
            reference_time=reference,
            valid_count=ingest.valid_count,
            duplicate_count=ingest.duplicate_count,
            invalid_count=ingest.invalid_count,
        )
        return self._analyse(run, ingest, plugins, settings, reference)

    # -------------------------------------------------------------- internals

    @contextmanager
    def _timed(self, stage: str) -> Iterator[None]:
        """Tell the observer how long a stage took. Never part of the result."""
        started = time.perf_counter()
        try:
            yield
        finally:
            if self._on_stage is not None:
                self._on_stage(stage, time.perf_counter() - started)

    def _analyse(
        self,
        run: RunMeta,
        ingest: IngestResult,
        plugins: Sequence[object],
        settings: Mapping[str, object],
        reference: datetime,
    ) -> AnalysisResult:
        events = ingest.events
        base_ctx = AnalysisContext(
            run_id=run.run_id, reference_time=reference, settings=settings
        )

        with self._timed("correlate"):
            incidents, correlation_findings = self._correlator.correlate(events, base_ctx)
        ctx = AnalysisContext(
            run_id=run.run_id,
            reference_time=reference,
            settings=settings,
            incidents=incidents,
        )
        with self._timed("rules"):
            plugin_findings, plugin_runs = self._plugins.run_all(plugins, events, ctx)  # type: ignore[arg-type]

        with self._timed("score"):
            merged = self._merge(plugin_findings, correlation_findings)
            scored = self._score_all(merged, events, incidents, ctx)

        return AnalysisResult(
            run=RunMeta(
                run_id=run.run_id,
                fingerprint=run.fingerprint,
                created_at=run.created_at,
                status=RunStatus.COMPLETED,
                reference_time=reference,
                valid_count=ingest.valid_count,
                duplicate_count=ingest.duplicate_count,
                invalid_count=ingest.invalid_count,
            ),
            ingest=ingest,
            incidents=incidents,
            findings=scored,
            plugin_runs=plugin_runs,
        )

    @staticmethod
    def _merge(*groups: Sequence[Finding]) -> tuple[Finding, ...]:
        """De-duplicate by content-derived id, then order deterministically."""
        unique: dict[str, Finding] = {}
        for group in groups:
            for finding in group:
                unique.setdefault(finding.finding_id, finding)
        return tuple(sorted(unique.values(), key=lambda f: (f.rule_id, f.finding_id)))

    def _score_all(
        self,
        findings: Sequence[Finding],
        events: Sequence[Event],
        incidents: Sequence[Incident],
        ctx: AnalysisContext,
    ) -> tuple[Finding, ...]:
        by_event = {event.event_id: event for event in events}
        by_incident = {incident.incident_id: incident for incident in incidents}
        event_to_incident = {
            event_id: incident.incident_id
            for incident in incidents
            for event_id in incident.event_ids
        }

        scored: list[Finding] = []
        for finding in findings:
            incident_id = finding.incident_id or (
                event_to_incident.get(finding.evidence[0]) if finding.evidence else None
            )
            incident = by_incident.get(incident_id) if incident_id else None
            scored.append(self._risk.score(finding, by_event, incident, ctx))

        scored.sort(key=lambda f: (-(f.risk.score if f.risk else 0.0), f.rule_id, f.finding_id))
        return tuple(scored)

    def _update_baselines(self, result: AnalysisResult) -> None:
        """Record this run's observations so later runs have something to compare against.

        Done after persisting, and only for findings that name an actor and an
        asset, so the baseline stays a statement about a specific pair.
        """
        observations = []
        for finding in result.findings:
            actor = str(finding.details.get("actor", ""))
            asset = str(finding.details.get("asset_id", ""))
            if actor and asset:
                observations.append(
                    (
                        "actor_asset", f"{actor}|{asset}", finding.rule_id,
                        float(len(finding.evidence)),
                    )
                )
        if observations:
            self._repository.update_baselines(observations)


def _baseline_state(repository: AnalysisRepository) -> str:
    """Digest of the learned baseline, when the repository can provide one."""
    digest = getattr(repository, "baseline_digest", None)
    if callable(digest):
        return str(digest())
    return "unknown"


def _nested(settings: Mapping[str, object], path: str, default: object) -> object:
    node: object = settings
    for part in path.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return default
        node = node[part]
    return node


def _ruleset_version(settings: Mapping[str, object], plugins: Sequence[object]) -> str:
    """Identity of the active detection logic, not just a hand-maintained string."""
    declared = str(_nested(settings, "ruleset_version", "0.0.0"))
    parts = sorted(
        f"{getattr(p, 'plugin_id', '?')}@{getattr(p, 'version', '?')}" for p in plugins
    )
    return f"{declared}+{','.join(parts)}" if parts else declared
