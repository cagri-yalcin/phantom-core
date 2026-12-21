"""The sliding-window helpers decide whether a rule fires, so their semantics
are pinned here rather than left to the callers."""

from __future__ import annotations

from datetime import timedelta

import pytest

from phantom_core.domain.windows import distinct_actor_windows, sliding_window_hits
from tests.conftest import make_event

WINDOW = timedelta(minutes=5)

pytestmark = pytest.mark.unit


def test_three_events_inside_the_window_form_one_cluster() -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(3)]
    clusters = sliding_window_hits(events, 3, WINDOW)
    assert [tuple(e.event_id for e in c) for c in clusters] == [("E0", "E1", "E2")]


def test_window_is_a_time_window_not_a_chain_of_gaps() -> None:
    """Three events four minutes apart span eight minutes and must not fire.

    A gap-chaining implementation would accept this, which is the bug this test
    exists to prevent.
    """
    events = [make_event(f"E{i}", minutes=i * 4) for i in range(3)]
    assert sliding_window_hits(events, 3, WINDOW) == []


def test_below_threshold_produces_nothing() -> None:
    events = [make_event(f"E{i}", minutes=i) for i in range(2)]
    assert sliding_window_hits(events, 3, WINDOW) == []


def test_overlapping_hits_merge_into_one_cluster() -> None:
    events = [make_event(f"E{i}", seconds=i * 20) for i in range(6)]
    clusters = sliding_window_hits(events, 3, WINDOW)
    assert len(clusters) == 1
    assert len(clusters[0]) == 6


def test_separate_bursts_stay_separate() -> None:
    first = [make_event(f"A{i}", minutes=i) for i in range(3)]
    second = [make_event(f"B{i}", minutes=60 + i) for i in range(3)]
    clusters = sliding_window_hits([*first, *second], 3, WINDOW)
    assert len(clusters) == 2


def test_empty_input_is_not_an_error() -> None:
    assert sliding_window_hits([], 3, WINDOW) == []
    assert distinct_actor_windows([], 3, WINDOW) == []


def test_distinct_actors_counts_actors_not_events() -> None:
    """Five failures from one actor is not spraying; one each from five actors is."""
    same_actor = [make_event(f"E{i}", minutes=i, actor="u1") for i in range(5)]
    assert distinct_actor_windows(same_actor, 5, WINDOW) == []

    many_actors = [make_event(f"F{i}", minutes=i, actor=f"u{i}") for i in range(5)]
    clusters = distinct_actor_windows(many_actors, 5, WINDOW)
    assert len(clusters) == 1
    assert len({e.actor for e in clusters[0]}) == 5
