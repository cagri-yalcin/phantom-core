"""Risk scoring: bounds, monotonicity, determinism and explainability.

These are the properties ADR-2 claims. A claim without a test is an opinion.
"""

from __future__ import annotations

from typing import Any

import pytest

from phantom_core.domain.models import Finding, RiskLevel
from phantom_core.ports import AnalysisContext
from phantom_core.risk.model import FLOAT64_ORDERING_LIMIT, ExplainableRiskModel, saturate
from tests.conftest import BASE_TIME, make_event

pytestmark = pytest.mark.unit


def _context(settings: dict[str, Any], **overrides: Any) -> AnalysisContext:
    return AnalysisContext(
        run_id="test",
        reference_time=overrides.pop("reference_time", BASE_TIME),
        settings=settings,
    )


def _finding(events: list[Any], rule_id: str = "P-1", **details: Any) -> Finding:
    evidence = tuple(e.event_id for e in events)
    base = {"actor": events[0].actor, "asset_id": events[0].asset_id, "threshold": 3}
    base.update(details)
    return Finding(
        finding_id=Finding.make_id(rule_id, evidence),
        rule_id=rule_id,
        plugin="test",
        title="test finding",
        evidence=evidence,
        details=base,
    )


# ------------------------------------------------------------------ saturation


@pytest.mark.parametrize("raw", [0.0, 1.0, 10.0, 36.4, 100.0, 500.0])
def test_score_stays_inside_the_contract_range(raw: float) -> None:
    assert 0.0 <= saturate(raw) <= 100.0


def test_saturation_is_monotonic_over_the_usable_range() -> None:
    previous = -1.0
    for step in range(0, 2001):
        value = saturate(step / 10)
        assert value >= previous
        previous = value


def test_saturation_separates_totals_that_clipping_would_collapse() -> None:
    """The whole reason ADR-2 rejects ``min(total, 100)``."""
    assert min(100.0, 100.0) == min(500.0, 100.0)
    assert saturate(100.0) < saturate(500.0)


def test_ordering_limit_is_far_above_the_configured_weight_budget(settings: dict[str, Any]) -> None:
    """Documents where float64 stops separating totals, and that we are nowhere near it."""
    weights = settings["risk"]["weights"]
    positive_budget = sum(v for k, v in weights.items() if k != "recency_decay")
    assert positive_budget < FLOAT64_ORDERING_LIMIT / 10


def test_negative_total_floors_at_zero() -> None:
    assert saturate(-50.0) == 0.0


# --------------------------------------------------------------- contributions


def test_every_contribution_carries_a_reason(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    scored = ExplainableRiskModel().score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    assert scored.risk is not None
    assert len(scored.risk.contributions) == 8
    for contribution in scored.risk.contributions:
        assert contribution.reason.strip()
        assert contribution.inputs


def test_contributions_sum_to_the_raw_total(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    scored = ExplainableRiskModel().score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    assert scored.risk is not None
    assert scored.risk.raw == pytest.approx(
        sum(c.value for c in scored.risk.contributions), abs=1e-6
    )


def test_missing_baseline_is_declared_not_silently_skipped(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    scored = ExplainableRiskModel().score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    assert scored.risk is not None
    contribution = scored.risk.contribution("baseline_deviation")
    assert contribution is not None
    assert contribution.value == 0.0
    assert "baseline" in contribution.reason.lower()


def test_unconfigured_asset_scores_neutral_and_says_so(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i, asset_id="LAB-999") for i in range(3)]
    scored = ExplainableRiskModel().score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    assert scored.risk is not None
    contribution = scored.risk.contribution("asset_criticality")
    assert contribution is not None
    assert contribution.value == 0.0
    assert "not configured" in contribution.reason


def test_recency_contribution_is_never_positive(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    from datetime import timedelta

    scored = ExplainableRiskModel().score(
        _finding(events),
        {e.event_id: e for e in events},
        None,
        _context(settings, reference_time=BASE_TIME + timedelta(days=30)),
    )
    assert scored.risk is not None
    contribution = scored.risk.contribution("recency_decay")
    assert contribution is not None
    assert contribution.value < 0


# ----------------------------------------------------------------- behaviour


def test_more_events_never_lower_the_score(settings: dict[str, Any]) -> None:
    model = ExplainableRiskModel()
    scores: list[float] = []
    for count in (3, 5, 10, 40):
        events = [make_event(f"E{i}", seconds=i * 10) for i in range(count)]
        scored = model.score(
            _finding(events), {e.event_id: e for e in events}, None, _context(settings)
        )
        assert scored.risk is not None
        scores.append(scored.risk.score)
    assert scores == sorted(scores)


def test_higher_severity_raises_the_score(settings: dict[str, Any]) -> None:
    model = ExplainableRiskModel()
    low = [make_event(f"E{i}", minutes=i, severity=1) for i in range(3)]
    high = [make_event(f"F{i}", minutes=i, severity=4) for i in range(3)]
    low_scored = model.score(_finding(low), {e.event_id: e for e in low}, None, _context(settings))
    high_scored = model.score(
        _finding(high), {e.event_id: e for e in high}, None, _context(settings)
    )
    assert low_scored.risk is not None and high_scored.risk is not None
    assert high_scored.risk.score > low_scored.risk.score


def test_identical_input_gives_an_identical_score(settings: dict[str, Any]) -> None:
    """NFR-2: no wall clock, no randomness, no dict ordering in the result."""
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    model = ExplainableRiskModel()
    first = model.score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    second = model.score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    assert first.risk is not None and second.risk is not None
    assert first.risk.raw == second.risk.raw
    assert first.risk.score == second.risk.score
    assert [c.value for c in first.risk.contributions] == [
        c.value for c in second.risk.contributions
    ]


def test_worked_example_matches_the_architecture_document(settings: dict[str, Any]) -> None:
    """ARCHITECTURE section 7.4 publishes these numbers; they must stay true."""
    from datetime import timedelta

    from phantom_core.domain.models import Incident, Stage

    events = [make_event(f"E0{i}", minutes=i - 1) for i in (1, 2, 3)]
    incident = Incident(
        incident_id="INC-E01",
        actors=frozenset({"u1"}),
        assets=frozenset({"LAB-01"}),
        started_at=events[0].timestamp,
        ended_at=events[-1].timestamp,
        stages=(Stage.ACCESS, Stage.RECON_ACCESS),
        event_ids=tuple(e.event_id for e in events),
    )
    scored = ExplainableRiskModel().score(
        _finding(events),
        {e.event_id: e for e in events},
        incident,
        _context(settings, reference_time=BASE_TIME + timedelta(minutes=60)),
    )
    assert scored.risk is not None
    expected = {
        "severity_base": 12.5,
        "rule_prior": 0.0,
        "volume": 5.78,
        "velocity": 2.25,
        "asset_criticality": 6.0,
        "chain_depth": 10.0,
        "baseline_deviation": 0.0,
        "recency_decay": -0.13,
    }
    actual = {c.name: round(c.value, 2) for c in scored.risk.contributions}
    assert actual == expected
    assert scored.risk.score == pytest.approx(55.46, abs=0.01)
    assert scored.risk.level is RiskLevel.MEDIUM


def test_a_finding_with_no_resolvable_evidence_scores_zero(settings: dict[str, Any]) -> None:
    events = [make_event("E1")]
    orphan = Finding(
        finding_id="deadbeef",
        rule_id="P-1",
        plugin="test",
        title="orphan",
        evidence=("MISSING",),
    )
    scored = ExplainableRiskModel().score(
        orphan, {e.event_id: e for e in events}, None, _context(settings)
    )
    assert scored.risk is not None
    assert scored.risk.score == 0.0
    assert scored.risk.level is RiskLevel.INFO


def test_rule_prior_lifts_a_pattern_whose_events_are_low_severity(
    settings: dict[str, Any],
) -> None:
    """Lateral movement is made of severity-1 successful logins; the prior is what ranks it."""
    events = [
        make_event(f"L{i}", minutes=i, event_type="login_success", severity=1,
                   asset_id=f"LAB-0{i}")
        for i in range(4)
    ]
    model = ExplainableRiskModel()
    by_id = {e.event_id: e for e in events}
    as_lateral = model.score(_finding(events, rule_id="P-2"), by_id, None, _context(settings))
    as_burst = model.score(_finding(events, rule_id="P-1"), by_id, None, _context(settings))
    assert as_lateral.risk is not None and as_burst.risk is not None
    prior = as_lateral.risk.contribution("rule_prior")
    assert prior is not None and prior.value == 20.0
    assert as_lateral.risk.score > as_burst.risk.score


def test_rule_prior_is_capped_by_its_weight(settings: dict[str, Any]) -> None:
    settings["risk"]["rule_priors"]["P-1"] = 999
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    scored = ExplainableRiskModel().score(
        _finding(events), {e.event_id: e for e in events}, None, _context(settings)
    )
    assert scored.risk is not None
    prior = scored.risk.contribution("rule_prior")
    assert prior is not None
    assert prior.value == settings["risk"]["weights"]["rule_prior"]


def test_unknown_rule_gets_no_prior(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    scored = ExplainableRiskModel().score(
        _finding(events, rule_id="X-404"), {e.event_id: e for e in events}, None,
        _context(settings),
    )
    assert scored.risk is not None
    prior = scored.risk.contribution("rule_prior")
    assert prior is not None and prior.value == 0.0
