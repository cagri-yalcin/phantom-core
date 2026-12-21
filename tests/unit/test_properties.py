"""Property-based tests.

The example-based tests check cases somebody thought of. These generate
thousands of inputs and check the statements that must hold for *every* input:
the collector partitions its input, the correlator ignores input order, the
window helper is both sound and complete, and the score is bounded and
monotonic. When one fails, Hypothesis shrinks the input to the smallest case
that breaks it.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from phantom_core.correlate.graph import GraphCorrelator
from phantom_core.domain.models import Event
from phantom_core.domain.windows import sliding_window_hits
from phantom_core.ingest.collector import DataCollector
from phantom_core.ports import AnalysisContext
from phantom_core.risk.model import saturate
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)
SETTINGS: dict[str, Any] = yaml.safe_load(
    (REPO_ROOT / "config" / "default.yaml").read_text(encoding="utf-8")
)
FIELDS = ("event_id", "timestamp", "source", "asset_id", "event_type", "severity", "actor")
EVENT_TYPES = ("login_failed", "login_success", "file_changed", "error", "privilege_change")


class _ListSource:
    """In-memory EventSource, so the property runs without touching disk."""

    format_name = "memory"

    def __init__(self, records: list[dict[str, str]]) -> None:
        self._records = records

    def read(self) -> Any:
        yield from enumerate(self._records, start=1)

    def content_digest(self) -> str:
        return "memory"


# ----------------------------------------------------------------- strategies

_text = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=12)

def _iso_utc(seconds: int) -> str:
    return (BASE + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def _iso_naive(seconds: int) -> str:
    return (BASE + timedelta(seconds=seconds)).replace(tzinfo=None).isoformat()


_timestamp = st.one_of(
    st.integers(0, 10_000).map(_iso_utc),
    st.integers(0, 10_000).map(_iso_naive),
    _text,
)

_severity = st.one_of(st.integers(-3, 9).map(str), _text)

_record = st.fixed_dictionaries(
    {
        "event_id": st.sampled_from([f"E{i}" for i in range(15)]),
        "timestamp": _timestamp,
        "source": st.sampled_from(["auth", "file", "app", ""]),
        "asset_id": st.sampled_from(["LAB-01", "LAB-02", "LAB-03", ""]),
        "event_type": st.sampled_from([*EVENT_TYPES, "weird", ""]),
        "severity": _severity,
        "actor": st.sampled_from(["u1", "u2", "u3", "svc", ""]),
    }
)


def _event(i: int, seconds: int, actor: str, asset: str, kind: str, severity: int) -> Event:
    return Event(
        event_id=f"P{i:04d}",
        timestamp=BASE + timedelta(seconds=seconds),
        source="auth",
        asset_id=asset,
        event_type=kind,
        severity=severity,
        actor=actor,
    )


_events = st.lists(
    st.tuples(
        st.integers(0, 3_600),
        st.sampled_from(["u1", "u2", "u3", "u4", "u5", "u6"]),
        st.sampled_from(["LAB-01", "LAB-02", "LAB-03", "LAB-04"]),
        st.sampled_from(EVENT_TYPES),
        st.integers(0, 4),
    ),
    max_size=60,
).map(lambda rows: [_event(i, *row) for i, row in enumerate(rows)])


# ------------------------------------------------------------------ collector


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(_record, max_size=40))
def test_collector_partitions_every_record_exactly_once(records: list[dict[str, str]]) -> None:
    """valid + duplicate + invalid == total, for any input, and nothing raises."""
    result = DataCollector().collect(_ListSource(records))
    assert result.total_records == len(records)
    assert result.valid_count + result.duplicate_count + result.invalid_count == len(records)
    assert len({e.event_id for e in result.events}) == result.valid_count


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(_record, max_size=40))
def test_every_accepted_event_honours_the_contract(records: list[dict[str, str]]) -> None:
    for event in DataCollector().collect(_ListSource(records)).events:
        assert event.timestamp.utcoffset() == timedelta(0)
        assert 0 <= event.severity <= 4
        assert all(getattr(event, name) != "" for name in ("event_id", "asset_id", "actor"))


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(_record, max_size=40))
def test_every_rejection_states_a_reason(records: list[dict[str, str]]) -> None:
    for rejected in DataCollector().collect(_ListSource(records)).rejected:
        assert rejected.reasons
        assert all(reason.strip() for reason in rejected.reasons)


# ----------------------------------------------------------------- correlator


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_events, st.randoms(use_true_random=False))
def test_correlation_ignores_input_order(events: list[Event], rnd: random.Random) -> None:
    """Same events in any order must give the same incidents and the same findings."""
    ctx = AnalysisContext(run_id="p", reference_time=BASE, settings=SETTINGS)
    shuffled = list(events)
    rnd.shuffle(shuffled)
    first = GraphCorrelator().correlate(events, ctx)
    second = GraphCorrelator().correlate(shuffled, ctx)
    assert [i.incident_id for i in first[0]] == [i.incident_id for i in second[0]]
    assert [f.finding_id for f in first[1]] == [f.finding_id for f in second[1]]


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_events)
def test_incidents_partition_the_events(events: list[Event]) -> None:
    ctx = AnalysisContext(run_id="p", reference_time=BASE, settings=SETTINGS)
    incidents, findings = GraphCorrelator().correlate(events, ctx)
    covered = [eid for incident in incidents for eid in incident.event_ids]
    assert sorted(covered) == sorted(e.event_id for e in events)
    known = {e.event_id for e in events}
    for finding in findings:
        assert set(finding.evidence) <= known


# --------------------------------------------------------------------- window


@settings(max_examples=600)
@given(
    st.lists(st.integers(0, 1_800), max_size=30).map(sorted),
    st.integers(1, 5),
    st.integers(10, 600),
)
def test_sliding_window_clusters_are_exactly_the_merged_dense_windows(
    offsets: list[int], threshold: int, window_seconds: int
) -> None:
    """The full specification, recomputed independently by brute force.

    A *dense window* is a run of events no longer than ``window`` that holds at
    least ``threshold`` events. Dense windows that share an event belong to the
    same burst. The helper must return exactly those bursts: no fewer (it would
    miss an attack), no more, and none merged across a gap.

    A weaker version of this test ("every cluster contains a dense window")
    passed even with the ``+ 1`` merge bug from AIL-009 put back, because that
    bug merges two real bursts into one and each half is still dense. Checking
    the exact partition is what catches it.
    """
    events = [_event(i, s, "u1", "LAB-01", "login_failed", 2) for i, s in enumerate(offsets)]
    window = timedelta(seconds=window_seconds)

    dense: list[tuple[int, int]] = []
    for i in range(len(events)):
        j = i
        while j + 1 < len(events) and events[j + 1].timestamp - events[i].timestamp <= window:
            j += 1
        if j - i + 1 >= threshold:
            dense.append((i, j))

    expected: list[list[int]] = []
    for i, j in sorted(dense):
        if expected and i <= expected[-1][1]:
            expected[-1][1] = max(expected[-1][1], j)
        else:
            expected.append([i, j])

    clusters = sliding_window_hits(events, threshold, window)
    actual = [[int(c[0].event_id[1:]), int(c[-1].event_id[1:])] for c in clusters]
    assert actual == expected


# ----------------------------------------------------------------------- risk


@given(st.floats(-1e3, 1e3, allow_nan=False), st.floats(-1e3, 1e3, allow_nan=False))
def test_saturation_is_monotonic_and_bounded(a: float, b: float) -> None:
    low, high = sorted((a, b))
    assert 0.0 <= saturate(low) <= saturate(high) <= 100.0
