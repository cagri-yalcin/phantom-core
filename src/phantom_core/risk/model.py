"""Contribution-based, explainable risk scoring.

A score here is never just a number. It is the sum of named, signed
contributions, each carrying the inputs it was computed from and a sentence
saying why it moved the score. The sentences are produced from templates and the
computed inputs, not from a language model, so the explanation is as
reproducible as the number it explains.

Bounding uses saturation rather than clipping. ``min(total, 100)`` would put ten
failed logins and five hundred failed logins on the same score and destroy the
analyst's ordering, which is the one thing the score exists to provide
(ADR-2).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime

from phantom_core.domain.models import (
    SEVERITY_MAX,
    Contribution,
    Event,
    Finding,
    Incident,
    RiskLevel,
    RiskScore,
)
from phantom_core.ports import AnalysisContext

#: ``(n, mean, variance)`` observed so far for a scope/key/rule triple.
BaselineLookup = Callable[[str, str, str], tuple[int, float, float]]

DEFAULT_WEIGHTS: Mapping[str, float] = {
    "severity_base": 25.0,
    "rule_prior": 25.0,
    "volume": 20.0,
    "velocity": 15.0,
    "asset_criticality": 10.0,
    "chain_depth": 20.0,
    "baseline_deviation": 10.0,
    "recency_decay": 10.0,
}
DEFAULT_TAU = 45.0
DEFAULT_VOLUME_REFERENCE = 10
DEFAULT_RATE_REFERENCE_PER_MIN = 10.0
DEFAULT_RECENCY_HALF_LIFE_HOURS = 72
DEFAULT_MAX_STAGES = 3
DEFAULT_LEVELS: Mapping[str, float] = {"low": 20, "medium": 40, "high": 60, "critical": 80}

#: Beyond this raw total, ``saturate`` returns exactly 100.0 in float64 and
#: ordering is no longer preserved. The configured weight budget is far below
#: it; a ruleset that raises the budget past this must re-tune ``tau``.
FLOAT64_ORDERING_LIMIT = 1685.0


def saturate(raw: float, tau: float = DEFAULT_TAU) -> float:
    """Map an unbounded non-negative total onto ``[0, 100]``, monotonically."""
    return 100.0 * (1.0 - math.exp(-max(0.0, raw) / tau))


def _as_float(value: object, default: float) -> float:
    """Coerce an untyped configuration value, falling back rather than raising."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: object, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class ExplainableRiskModel:
    """Scores a finding from its evidence, its incident and the configuration."""

    def __init__(self, baseline_lookup: BaselineLookup | None = None) -> None:
        self._baseline = baseline_lookup

    # ------------------------------------------------------------------ api

    def score(
        self,
        finding: Finding,
        events: Mapping[str, Event],
        incident: Incident | None,
        ctx: AnalysisContext,
    ) -> Finding:
        evidence = [events[eid] for eid in finding.evidence if eid in events]
        if not evidence:
            empty = RiskScore(raw=0.0, score=0.0, level=RiskLevel.INFO, contributions=())
            return finding.with_risk(empty)

        weights = self._weights(ctx)
        contributions = (
            self._severity_base(evidence, weights),
            self._rule_prior(finding, weights, ctx),
            self._volume(finding, evidence, weights, ctx),
            self._velocity(evidence, weights, ctx),
            self._asset_criticality(evidence, weights, ctx),
            self._chain_depth(finding, incident, weights, ctx),
            self._baseline_deviation(finding, evidence, weights),
            self._recency_decay(evidence, weights, ctx),
        )

        raw = sum(c.value for c in contributions)
        tau = _as_float(ctx.setting("risk.tau", DEFAULT_TAU), DEFAULT_TAU)
        score = round(saturate(raw, tau), 2)
        return finding.with_risk(
            RiskScore(
                raw=round(raw, 6),
                score=score,
                level=self._level(score, ctx),
                contributions=contributions,
            ),
            incident_id=incident.incident_id if incident else finding.incident_id,
        )

    # -------------------------------------------------------- contributions

    def _severity_base(
        self, evidence: Sequence[Event], weights: Mapping[str, float]
    ) -> Contribution:
        """The worst event sets the floor; an analyst triages by worst case."""
        weight = weights["severity_base"]
        worst = max(e.severity for e in evidence)
        value = weight * worst / SEVERITY_MAX
        return Contribution(
            name="severity_base",
            value=round(value, 6),
            weight=weight,
            inputs={"max_severity": worst, "severity_scale": SEVERITY_MAX},
            reason=(
                f"Highest severity among the {len(evidence)} evidence events is "
                f"{worst} of {SEVERITY_MAX}."
            ),
        )

    def _rule_prior(
        self, finding: Finding, weights: Mapping[str, float], ctx: AnalysisContext
    ) -> Contribution:
        """How serious the pattern is in itself, independent of per-event severity.

        Severity is assigned per event by the source, and a successful login is
        severity 1 everywhere. A rule built from successful logins - lateral
        movement - therefore scored *below* three mistyped passwords until this
        contribution existed: the 100k-event benchmark ranked a real intruder
        last. The prior is configured per rule, capped by the weight, and is
        zero for the contract rule P-1, so the published worked example is
        unchanged.
        """
        weight = weights["rule_prior"]
        configured = ctx.setting("risk.rule_priors", {})
        table: Mapping[str, object] = configured if isinstance(configured, Mapping) else {}
        prior = max(0.0, min(weight, _as_float(table.get(finding.rule_id, 0.0), 0.0)))
        return Contribution(
            name="rule_prior",
            value=round(prior, 6),
            weight=weight,
            inputs={"rule_id": finding.rule_id, "configured_prior": prior},
            reason=(
                f"Pattern {finding.rule_id} carries a configured prior of {prior:+.0f}; "
                "per-event severity alone under-states this pattern."
                if prior > 0
                else f"Pattern {finding.rule_id} carries no prior; its risk comes from "
                "its evidence alone."
            ),
        )

    def _volume(
        self,
        finding: Finding,
        evidence: Sequence[Event],
        weights: Mapping[str, float],
        ctx: AnalysisContext,
    ) -> Contribution:
        """Logarithmic: 3 -> 6 events matters more than 300 -> 600."""
        weight = weights["volume"]
        count = len(evidence)
        threshold = max(1, _as_int(finding.details.get("threshold", 1), 1))
        reference = max(
            2,
            _as_int(ctx.setting("risk.volume_reference", DEFAULT_VOLUME_REFERENCE),
                    DEFAULT_VOLUME_REFERENCE),
        )
        ratio = math.log(1 + count / threshold) / math.log(1 + reference)
        value = weight * min(1.0, ratio)
        return Contribution(
            name="volume",
            value=round(value, 6),
            weight=weight,
            inputs={"count": count, "threshold": threshold, "reference_multiple": reference},
            reason=(
                f"{count} events against a threshold of {threshold}; scored "
                f"logarithmically so that saturation needs {reference}x the threshold."
            ),
        )

    def _velocity(
        self, evidence: Sequence[Event], weights: Mapping[str, float], ctx: AnalysisContext
    ) -> Contribution:
        """Three attempts in ten seconds is automation; three in five minutes is a person."""
        weight = weights["velocity"]
        span_seconds = (evidence[-1].timestamp - evidence[0].timestamp).total_seconds()
        span_minutes = max(span_seconds / 60.0, 1.0)
        rate = len(evidence) / span_minutes
        reference = _as_float(
            ctx.setting("risk.rate_reference_per_min", DEFAULT_RATE_REFERENCE_PER_MIN),
            DEFAULT_RATE_REFERENCE_PER_MIN,
        )
        value = weight * min(1.0, rate / reference) if reference > 0 else 0.0
        return Contribution(
            name="velocity",
            value=round(value, 6),
            weight=weight,
            inputs={
                "events_per_minute": round(rate, 4),
                "span_seconds": round(span_seconds, 3),
                "automation_reference_per_min": reference,
            },
            reason=(
                f"{rate:.2f} events per minute over {span_seconds:.0f}s, against an "
                f"automation reference of {reference:.0f}/min."
            ),
        )

    def _asset_criticality(
        self, evidence: Sequence[Event], weights: Mapping[str, float], ctx: AnalysisContext
    ) -> Contribution:
        """Signed: an asset below neutral criticality lowers the score."""
        weight = weights["asset_criticality"]
        default = _as_float(
            ctx.setting("assets.default_criticality", 0.5), 0.5
        )
        table = ctx.setting("assets.criticality", {})
        lookup: Mapping[str, object] = table if isinstance(table, Mapping) else {}
        assets = sorted({e.asset_id for e in evidence})
        scores = {a: _as_float(lookup.get(a, default), default) for a in assets}
        peak_asset = max(scores, key=lambda a: (scores[a], a))
        peak = scores[peak_asset]
        value = weight * (peak - 0.5) * 2
        known = peak_asset in lookup
        return Contribution(
            name="asset_criticality",
            value=round(value, 6),
            weight=weight,
            inputs={"asset_id": peak_asset, "criticality": peak, "neutral": 0.5},
            reason=(
                f"Most critical affected asset {peak_asset} has criticality {peak:.2f}"
                + ("" if known else " (not configured, neutral default applied)")
                + "."
            ),
        )

    def _chain_depth(
        self,
        finding: Finding,
        incident: Incident | None,
        weights: Mapping[str, float],
        ctx: AnalysisContext,
    ) -> Contribution:
        """Multi-stage activity is an intrusion; single-stage activity is usually noise."""
        weight = weights["chain_depth"]
        max_stages = max(
            2, _as_int(ctx.setting("risk.max_stages", DEFAULT_MAX_STAGES), DEFAULT_MAX_STAGES)
        )
        detail_stages = _as_int(finding.details.get("stage_count", 0), 0)
        stages = max(detail_stages, incident.stage_count if incident else 0, 1)
        stages = min(stages, max_stages)
        value = weight * (stages - 1) / (max_stages - 1)
        return Contribution(
            name="chain_depth",
            value=round(value, 6),
            weight=weight,
            inputs={"stages": stages, "max_stages": max_stages},
            reason=(
                f"Correlated activity spans {stages} of {max_stages} intrusion stages."
                if stages > 1
                else "Activity sits in a single intrusion stage."
            ),
        )

    def _baseline_deviation(
        self, finding: Finding, evidence: Sequence[Event], weights: Mapping[str, float]
    ) -> Contribution:
        """Five failures on a server that never fails outrank five on a shared kiosk."""
        weight = weights["baseline_deviation"]
        actor = str(finding.details.get("actor", ""))
        asset = str(finding.details.get("asset_id", ""))
        key = f"{actor}|{asset}"
        observed = float(len(evidence))

        if self._baseline is None or not actor or not asset:
            return Contribution(
                name="baseline_deviation",
                value=0.0,
                weight=weight,
                inputs={"observed": observed, "samples": 0},
                reason="No baseline available for this actor and asset; contribution is zero.",
            )

        count, mean, variance = self._baseline("actor_asset", key, finding.rule_id)
        if count < 2:
            return Contribution(
                name="baseline_deviation",
                value=0.0,
                weight=weight,
                inputs={"observed": observed, "samples": count},
                reason=(
                    f"Baseline has {count} prior observation(s), too few to compare; "
                    "contribution is zero."
                ),
            )

        deviation = math.sqrt(max(variance, 0.0))
        z = (observed - mean) / max(deviation, 1.0)
        value = weight * math.tanh(z / 3)
        return Contribution(
            name="baseline_deviation",
            value=round(value, 6),
            weight=weight,
            inputs={
                "observed": observed,
                "baseline_mean": round(mean, 4),
                "baseline_stddev": round(deviation, 4),
                "z": round(z, 4),
                "samples": count,
            },
            reason=(
                f"{observed:.0f} events against a baseline mean of {mean:.2f} "
                f"(z = {z:+.2f} over {count} prior runs)."
            ),
        )

    def _recency_decay(
        self, evidence: Sequence[Event], weights: Mapping[str, float], ctx: AnalysisContext
    ) -> Contribution:
        """Negative by construction: an old finding yields priority to a fresh one."""
        weight = weights["recency_decay"]
        half_life = max(
            1.0,
            _as_float(
                ctx.setting("risk.recency_half_life_hours", DEFAULT_RECENCY_HALF_LIFE_HOURS),
                float(DEFAULT_RECENCY_HALF_LIFE_HOURS),
            ),
        )
        reference: datetime = ctx.reference_time
        age_hours = max(0.0, (reference - evidence[-1].timestamp).total_seconds() / 3600.0)
        value = -weight * (1 - math.exp(-age_hours / half_life))
        return Contribution(
            name="recency_decay",
            value=round(value, 6),
            weight=weight,
            inputs={"age_hours": round(age_hours, 4), "half_life_hours": half_life},
            reason=(
                f"Newest evidence is {age_hours:.1f}h before the reference time "
                f"{reference.isoformat()} (half-life {half_life:.0f}h)."
            ),
        )

    # --------------------------------------------------------------- helpers

    def _weights(self, ctx: AnalysisContext) -> Mapping[str, float]:
        configured = ctx.setting("risk.weights", {})
        table: Mapping[str, object] = configured if isinstance(configured, Mapping) else {}
        return {
            name: _as_float(table.get(name, default), default)
            for name, default in DEFAULT_WEIGHTS.items()
        }

    def _level(self, score: float, ctx: AnalysisContext) -> RiskLevel:
        configured = ctx.setting("risk.levels", {})
        table: Mapping[str, object] = configured if isinstance(configured, Mapping) else {}
        cutoffs = {
            name: _as_float(table.get(name, default), default)
            for name, default in DEFAULT_LEVELS.items()
        }
        if score >= cutoffs["critical"]:
            return RiskLevel.CRITICAL
        if score >= cutoffs["high"]:
            return RiskLevel.HIGH
        if score >= cutoffs["medium"]:
            return RiskLevel.MEDIUM
        if score >= cutoffs["low"]:
            return RiskLevel.LOW
        return RiskLevel.INFO
