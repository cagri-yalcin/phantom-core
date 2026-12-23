"""Ports: the only thing the core is allowed to know about the outside world.

Every protocol here is structural (``typing.Protocol``), so adapters do not
import the core to register themselves and the core never imports an adapter.
The dependency-boundary test enforces that direction.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from phantom_core.domain.models import (
    AnalysisResult,
    Decision,
    Event,
    Finding,
    Incident,
    IngestResult,
    PluginRun,
    RuleTriage,
    RunMeta,
    RunStatus,
    Verdict,
)

RawRecord = Mapping[str, str]
#: ``(scope, key, rule_id, value)``, one thing a run has seen.
Observation = tuple[str, str, str, float]


@runtime_checkable
class EventSource(Protocol):
    """Yields raw records from some medium. Validation happens later, in the core."""

    format_name: str

    def read(self) -> Iterator[tuple[int, RawRecord]]:
        """Yield ``(line_no, record)`` pairs in file order."""
        ...

    def content_digest(self) -> str:
        """Stable digest of the underlying bytes, for provenance."""
        ...


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    """Read-only context handed to each plugin.

    Plugins get configuration and the reference time, never a database handle
    and never a logger that could leak event data. Keeping this narrow is what
    makes plugin runs reproducible.
    """

    run_id: str
    reference_time: datetime
    settings: Mapping[str, object]
    incidents: tuple[Incident, ...] = ()

    def setting(self, key: str, default: object = None) -> object:
        """Dotted-path lookup into the effective configuration."""
        node: object = self.settings
        for part in key.split("."):
            if not isinstance(node, Mapping) or part not in node:
                return default
            node = node[part]
        return node


@runtime_checkable
class AnalysisPlugin(Protocol):
    """A detection rule. See ARCHITECTURE section 8 for the full contract."""

    plugin_id: str
    rule_ids: tuple[str, ...]
    version: str

    def configure(self, settings: Mapping[str, object]) -> None:
        """Bind configuration. Called once, before any ``analyze``."""
        ...

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        """Return findings. Must be deterministic and must not mutate ``events``."""
        ...


@runtime_checkable
class Correlator(Protocol):
    """Groups events into incidents and derives cross-event findings."""

    def correlate(
        self, events: Sequence[Event], ctx: AnalysisContext
    ) -> tuple[tuple[Incident, ...], tuple[Finding, ...]]:
        ...


@runtime_checkable
class RiskModel(Protocol):
    """Turns a finding plus its context into an explainable score."""

    def score(
        self,
        finding: Finding,
        events: Mapping[str, Event],
        incident: Incident | None,
        ctx: AnalysisContext,
    ) -> Finding:
        ...


@runtime_checkable
class ReportWriter(Protocol):
    """Serialises a result to a concrete format."""

    format_name: str

    def write(self, result: AnalysisResult) -> str:
        ...


@runtime_checkable
class AnalysisRepository(Protocol):
    """Persistence boundary. SQLite or PostgreSQL is decided behind it (ADR-18)."""

    def initialise(self) -> None: ...

    def find_run_by_fingerprint(self, fingerprint: str) -> RunMeta | None: ...

    def create_run(self, run: RunMeta) -> RunMeta:
        """Store the run and return it as stored.

        If another caller stored the same fingerprint first, the returned run
        carries that caller's id: the same analysis has one row, whoever wins.
        If that analysis is already finished, its row is left as it is and the
        returned status is ``COMPLETED``.
        """
        ...

    def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None: ...

    def get_run(self, run_id: str) -> RunMeta | None: ...

    def list_runs(self, limit: int = 50) -> tuple[RunMeta, ...]: ...

    def save_result(self, result: AnalysisResult) -> None:
        """Write the whole result atomically and idempotently."""
        ...

    def get_events(self, run_id: str) -> tuple[Event, ...]: ...

    def get_findings(self, run_id: str) -> tuple[Finding, ...]: ...

    def get_evidence(
        self, run_id: str, finding_id: str, limit: int
    ) -> tuple[int, tuple[Event, ...]]:
        """Total number of evidence events, and the first ``limit`` in time order."""
        ...

    def get_incidents(self, run_id: str) -> tuple[Incident, ...]: ...

    def get_ingest_summary(self, run_id: str) -> IngestResult | None: ...

    def get_plugin_runs(self, run_id: str) -> tuple[PluginRun, ...]: ...

    def add_decision(
        self,
        run_id: str,
        finding_id: str,
        verdict: Verdict,
        *,
        note: str,
        decided_by: str,
        decided_at: datetime,
    ) -> Decision:
        """Append a decision. Earlier ones are kept, never edited (ADR-15)."""
        ...

    def current_decisions(self, run_id: str) -> Mapping[str, Decision]:
        """Latest decision per finding of a run, where the evidence still matches."""
        ...

    def decision_history(self, run_id: str, finding_id: str) -> tuple[Decision, ...]: ...

    def triage_summary(self) -> tuple[RuleTriage, ...]: ...

    def baseline_for(self, scope: str, key: str, rule_id: str) -> tuple[int, float, float]:
        """Return ``(n, mean, variance)`` seen so far. ``(0, 0.0, 0.0)`` when unseen."""
        ...

    def update_baselines(self, observations: Sequence[Observation]) -> None:
        """Fold every observation into the running statistics, or none of them."""
        ...


@runtime_checkable
class JobQueue(Protocol):
    """Hands analysis work off the request path. See ADR-3."""

    async def submit(self, run_id: str, payload: Mapping[str, object]) -> None: ...

    async def recover_orphans(self) -> int:
        """Mark runs left ``running`` by a crash as failed. Returns how many."""
        ...


__all__ = [
    "AnalysisContext",
    "AnalysisPlugin",
    "AnalysisRepository",
    "Correlator",
    "EventSource",
    "JobQueue",
    "Observation",
    "RawRecord",
    "ReportWriter",
    "RiskModel",
]
