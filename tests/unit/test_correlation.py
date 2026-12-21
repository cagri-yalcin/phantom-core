"""Graph correlation: the patterns a single grouping key cannot see."""

from __future__ import annotations

from typing import Any

import pytest

from phantom_core.correlate.graph import (
    RULE_COMPROMISE_CHAIN,
    RULE_LATERAL_MOVEMENT,
    RULE_PASSWORD_SPRAYING,
    GraphCorrelator,
    UnionFind,
)
from phantom_core.ports import AnalysisContext
from tests.conftest import BASE_TIME, make_event

pytestmark = pytest.mark.unit


def _ctx(settings: dict[str, Any]) -> AnalysisContext:
    return AnalysisContext(run_id="test", reference_time=BASE_TIME, settings=settings)


def _rules(findings: Any) -> set[str]:
    return {f.rule_id for f in findings}


# ------------------------------------------------------------------ union-find


def test_union_find_groups_transitively() -> None:
    union = UnionFind(5)
    union.union(0, 1)
    union.union(1, 2)
    union.union(3, 4)
    groups = sorted(sorted(g) for g in union.groups().values())
    assert groups == [[0, 1, 2], [3, 4]]


def test_union_find_is_idempotent() -> None:
    union = UnionFind(3)
    union.union(0, 1)
    union.union(0, 1)
    assert len(union.groups()) == 2


# ------------------------------------------------------------------ incidents


def test_events_sharing_an_actor_join_one_incident(settings: dict[str, Any]) -> None:
    events = [
        make_event("E1", minutes=0, asset_id="LAB-01"),
        make_event("E2", minutes=1, asset_id="LAB-02"),
    ]
    incidents, _ = GraphCorrelator().correlate(events, _ctx(settings))
    assert len(incidents) == 1
    assert incidents[0].assets == {"LAB-01", "LAB-02"}


def test_an_idle_gap_longer_than_the_window_starts_a_new_incident(
    settings: dict[str, Any],
) -> None:
    events = [make_event("E1", minutes=0), make_event("E2", minutes=120)]
    incidents, _ = GraphCorrelator().correlate(events, _ctx(settings))
    assert len(incidents) == 2


def test_incident_identity_does_not_depend_on_input_order(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(4)]
    forward, _ = GraphCorrelator().correlate(events, _ctx(settings))
    backward, _ = GraphCorrelator().correlate(list(reversed(events)), _ctx(settings))
    assert [i.incident_id for i in forward] == [i.incident_id for i in backward]


def test_empty_input_yields_nothing(settings: dict[str, Any]) -> None:
    assert GraphCorrelator().correlate([], _ctx(settings)) == ((), ())


# ------------------------------------------------------------------- patterns


def test_lateral_movement_is_invisible_to_per_asset_grouping(settings: dict[str, Any]) -> None:
    """One actor authenticating on several assets: per-asset grouping splits it in two."""
    events = [
        make_event("E1", minutes=0, event_type="login_success", asset_id="LAB-01", severity=1),
        make_event("E2", minutes=2, event_type="login_success", asset_id="LAB-02", severity=1),
        make_event("E3", minutes=4, event_type="login_success", asset_id="LAB-03", severity=1),
    ]
    _, findings = GraphCorrelator().correlate(events, _ctx(settings))
    assert RULE_LATERAL_MOVEMENT in _rules(findings)
    lateral = next(f for f in findings if f.rule_id == RULE_LATERAL_MOVEMENT)
    assert lateral.details["distinct_assets"] == 3
    assert set(lateral.evidence) == {"E1", "E2", "E3"}


def test_password_spraying_is_invisible_to_per_actor_grouping(settings: dict[str, Any]) -> None:
    """Five actors failing once each: no single actor reaches any per-actor threshold."""
    events = [make_event(f"E{i}", minutes=i, actor=f"u{i}", asset_id="LAB-01") for i in range(5)]
    _, findings = GraphCorrelator().correlate(events, _ctx(settings))
    assert RULE_PASSWORD_SPRAYING in _rules(findings)
    spray = next(f for f in findings if f.rule_id == RULE_PASSWORD_SPRAYING)
    assert spray.details["distinct_actors"] == 5


def test_compromise_chain_requires_all_three_stages_in_order(settings: dict[str, Any]) -> None:
    events = [
        make_event("E1", minutes=0),
        make_event("E2", minutes=1),
        make_event("E3", minutes=2),
        make_event("E4", minutes=3, event_type="login_success", severity=1),
        make_event("E5", minutes=4, event_type="file_changed", severity=3, source="file"),
    ]
    _, findings = GraphCorrelator().correlate(events, _ctx(settings))
    assert RULE_COMPROMISE_CHAIN in _rules(findings)
    chain = next(f for f in findings if f.rule_id == RULE_COMPROMISE_CHAIN)
    assert chain.details["failed_before"] == 3
    assert chain.details["post_access_events"] == 1
    assert chain.details["stage_count"] == 3


def test_no_chain_without_post_access_activity(settings: dict[str, Any]) -> None:
    """Failures then a success is a plausible forgotten password, not a compromise."""
    events = [
        make_event("E1", minutes=0),
        make_event("E2", minutes=1),
        make_event("E3", minutes=2),
        make_event("E4", minutes=3, event_type="login_success", severity=1),
    ]
    _, findings = GraphCorrelator().correlate(events, _ctx(settings))
    assert RULE_COMPROMISE_CHAIN not in _rules(findings)


def test_correlator_does_not_emit_the_contract_rule(settings: dict[str, Any]) -> None:
    """P-1 belongs to the failed_login_threshold plugin; producing it twice invites drift."""
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    _, findings = GraphCorrelator().correlate(events, _ctx(settings))
    assert "P-1" not in _rules(findings)


def test_findings_do_not_mutate_their_input(settings: dict[str, Any]) -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    snapshot = list(events)
    GraphCorrelator().correlate(events, _ctx(settings))
    assert events == snapshot
