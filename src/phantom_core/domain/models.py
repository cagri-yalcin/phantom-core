"""Immutable domain types.

Every type here is frozen. Plugins receive events and cannot mutate them, which
is what makes the plugin purity contract (ARCHITECTURE section 8) enforceable
rather than aspirational.

This module imports from the standard library only. The dependency-boundary
test asserts that.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

SEVERITY_MIN = 0
SEVERITY_MAX = 4

#: Value used when a record carries an ``event_type`` outside the known
#: vocabulary. Unknown types are processed and reported, never dropped (Q-3).
UNKNOWN_EVENT_TYPE = "unknown"


#: The event types of the data contract.
KNOWN_EVENT_TYPES = frozenset(
    {"login_failed", "login_success", "file_changed", "error", "privilege_change"}
)


class Stage(str, Enum):
    """Position of an event within an intrusion, as configured."""

    RECON_ACCESS = "recon_access"
    ACCESS = "access"
    POST_ACCESS = "post_access"
    OTHER = "other"


class RiskLevel(str, Enum):
    """Bucketed risk, derived from the numeric score via configured cutoffs."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RunStatus(str, Enum):
    """Lifecycle of an analysis run. Persisted, so it survives a restart."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class PluginStatus(str, Enum):
    OK = "ok"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class Event:
    """A single normalised security event, conforming to the data contract."""

    event_id: str
    timestamp: datetime
    source: str
    asset_id: str
    event_type: str
    severity: int
    actor: str

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None:
            raise ValueError(f"event {self.event_id}: timestamp must be timezone-aware")
        if self.timestamp.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError(f"event {self.event_id}: timestamp must be UTC")
        if not SEVERITY_MIN <= self.severity <= SEVERITY_MAX:
            raise ValueError(
                f"event {self.event_id}: severity {self.severity} outside "
                f"{SEVERITY_MIN}-{SEVERITY_MAX}"
            )

    @property
    def sort_key(self) -> tuple[datetime, str]:
        """Total order used everywhere, so iteration never depends on insertion order."""
        return (self.timestamp, self.event_id)


@dataclass(frozen=True, slots=True)
class RejectedRecord:
    """A record that failed validation, with every reason it failed."""

    line_no: int
    raw: Mapping[str, str]
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DuplicateRecord:
    """A record whose ``event_id`` was already seen in this batch."""

    line_no: int
    event_id: str
    identical: bool
    """True when the duplicate is byte-identical to the first occurrence."""


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Outcome of reading one source: what survived and what did not."""

    events: tuple[Event, ...]
    duplicates: tuple[DuplicateRecord, ...]
    rejected: tuple[RejectedRecord, ...]
    total_records: int

    @property
    def valid_count(self) -> int:
        return len(self.events)

    @property
    def duplicate_count(self) -> int:
        return len(self.duplicates)

    @property
    def invalid_count(self) -> int:
        return len(self.rejected)


@dataclass(frozen=True, slots=True)
class Contribution:
    """One named, signed component of a risk score, with its justification."""

    name: str
    value: float
    weight: float
    inputs: Mapping[str, float | int | str]
    reason: str


@dataclass(frozen=True, slots=True)
class RiskScore:
    """A bounded, explainable score plus the contributions that produced it."""

    raw: float
    score: float
    level: RiskLevel
    contributions: tuple[Contribution, ...]

    def contribution(self, name: str) -> Contribution | None:
        for item in self.contributions:
            if item.name == name:
                return item
        return None


@dataclass(frozen=True, slots=True)
class Incident:
    """A connected group of events, produced by graph correlation."""

    incident_id: str
    actors: frozenset[str]
    assets: frozenset[str]
    started_at: datetime
    ended_at: datetime
    stages: tuple[Stage, ...]
    event_ids: tuple[str, ...]

    @property
    def stage_count(self) -> int:
        return len({s for s in self.stages if s is not Stage.OTHER})

    @property
    def span_seconds(self) -> float:
        return (self.ended_at - self.started_at).total_seconds()


@dataclass(frozen=True, slots=True)
class Finding:
    """A rule hit: what was found, which events prove it, and how risky it is."""

    finding_id: str
    rule_id: str
    plugin: str
    title: str
    evidence: tuple[str, ...]
    incident_id: str | None = None
    risk: RiskScore | None = None
    details: Mapping[str, float | int | str] = field(default_factory=dict)

    @staticmethod
    def make_id(rule_id: str, evidence: Sequence[str]) -> str:
        """Content-derived identifier, independent of the run.

        Two runs over the same data produce the same identifier, which is what
        makes re-runs idempotent (AC-6) and cross-run comparison possible (US-08).
        """
        payload = "\x00".join([rule_id, *sorted(evidence)])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def with_risk(self, risk: RiskScore, incident_id: str | None = None) -> Finding:
        """Return a copy carrying a score. The original stays untouched."""
        return Finding(
            finding_id=self.finding_id,
            rule_id=self.rule_id,
            plugin=self.plugin,
            title=self.title,
            evidence=self.evidence,
            incident_id=incident_id if incident_id is not None else self.incident_id,
            risk=risk,
            details=self.details,
        )


class Verdict(str, Enum):
    """What an analyst concluded about a finding."""

    OPEN = "open"
    CONFIRMED = "confirmed"
    FALSE_POSITIVE = "false_positive"


@dataclass(frozen=True, slots=True)
class Decision:
    """One analyst decision about one finding (ADR-15).

    ``evidence_digest`` covers the content of the evidence events. The finding
    id alone covers only their ids, and two unrelated files may both number
    their events E-1, E-2, ...: a "false positive" must not carry over to them.
    """

    finding_id: str
    evidence_digest: str
    rule_id: str
    run_id: str
    verdict: Verdict
    note: str
    decided_by: str
    decided_at: datetime


@dataclass(frozen=True, slots=True)
class RuleTriage:
    """How analysts judged the findings of one rule."""

    rule_id: str
    confirmed: int
    false_positive: int

    @property
    def precision(self) -> float | None:
        decided = self.confirmed + self.false_positive
        return self.confirmed / decided if decided else None


@dataclass(frozen=True, slots=True)
class PluginRun:
    """Per-plugin outcome, so a crashed rule is visible instead of silent."""

    plugin: str
    status: PluginStatus
    duration_ms: int
    finding_count: int
    error: str | None = None


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """Identity of an analysis run, decomposed so differences can be attributed.

    ``baseline_state`` is the digest of the learned baseline the run was scored
    against. Without it a run would not be a pure function of its inputs: the
    baseline contribution reads stored state, so two runs over identical data
    could differ and nothing would say why.
    """

    data_hash: str
    config_hash: str
    ruleset_version: str
    code_version: str
    baseline_state: str = "disabled"

    @property
    def value(self) -> str:
        payload = "\x00".join(
            [
                self.data_hash,
                self.config_hash,
                self.ruleset_version,
                self.code_version,
                self.baseline_state,
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]

    def differences(self, other: Fingerprint) -> tuple[str, ...]:
        """Which components differ. Answers 'why did the score change?'."""
        names = (
            "data_hash",
            "config_hash",
            "ruleset_version",
            "code_version",
            "baseline_state",
        )
        return tuple(n for n in names if getattr(self, n) != getattr(other, n))


@dataclass(frozen=True, slots=True)
class RunMeta:
    """Everything recorded about one analysis run."""

    run_id: str
    fingerprint: Fingerprint
    created_at: datetime
    status: RunStatus
    reference_time: datetime | None = None
    valid_count: int = 0
    duplicate_count: int = 0
    invalid_count: int = 0
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """The complete output of a run, ready to be persisted or reported."""

    run: RunMeta
    ingest: IngestResult
    incidents: tuple[Incident, ...]
    findings: tuple[Finding, ...]
    plugin_runs: tuple[PluginRun, ...]
