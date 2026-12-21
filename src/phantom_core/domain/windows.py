"""Pure sliding-window helpers over ordered events.

These live in the domain because they are algorithm, not infrastructure, and
because both the correlator and the plugins need them. Putting them here keeps
the plugin contract ("imports only ``domain`` and ``ports``") literally true
instead of carved out with an exception.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from datetime import timedelta

from phantom_core.domain.models import Event


def _merge_spans(spans: Sequence[tuple[int, int]]) -> list[list[int]]:
    """Merge spans that genuinely overlap in index space.

    Overlap, not adjacency: two bursts an hour apart can land on neighbouring
    indices, and merging them would report one impossible 60-minute burst
    instead of two real ones. Continuity is already covered by overlap, because
    a sliding window that keeps qualifying produces spans that share indices.
    """
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def sliding_window_hits(
    events: Sequence[Event], threshold: int, window: timedelta
) -> list[tuple[Event, ...]]:
    """Maximal clusters in which some window of length ``window`` holds >= ``threshold`` events.

    A strict reading of a "N events within T" rule: the window is a real time
    window, not a chain of gaps. Three events four minutes apart span eight
    minutes and do not satisfy "three within five minutes".

    Overlapping hits are merged so one burst produces one finding rather than
    one per qualifying event.
    """
    if threshold <= 0 or len(events) < threshold:
        return []

    spans: list[tuple[int, int]] = []
    queue: deque[int] = deque()
    for right, event in enumerate(events):
        queue.append(right)
        while events[queue[0]].timestamp < event.timestamp - window:
            queue.popleft()
        if len(queue) >= threshold:
            spans.append((queue[0], queue[-1]))
    if not spans:
        return []
    return [tuple(events[start : end + 1]) for start, end in _merge_spans(spans)]


def distinct_value_windows(
    events: Sequence[Event],
    threshold: int,
    window: timedelta,
    key: Callable[[Event], str],
) -> list[tuple[Event, ...]]:
    """Clusters in which a window holds events with >= ``threshold`` distinct ``key`` values.

    Counting distinct values rather than events is what separates a spread-out
    pattern from a burst: five failures from one actor is a burst, one failure
    each from five actors is spraying; three logins to one machine is a
    session, logins to three machines in minutes is lateral movement.
    """
    if threshold <= 0 or len(events) < threshold:
        return []

    spans: list[tuple[int, int]] = []
    queue: deque[int] = deque()
    counts: dict[str, int] = {}
    for right, event in enumerate(events):
        queue.append(right)
        value = key(event)
        counts[value] = counts.get(value, 0) + 1
        while events[queue[0]].timestamp < event.timestamp - window:
            dropped = key(events[queue.popleft()])
            counts[dropped] -= 1
            if counts[dropped] == 0:
                del counts[dropped]
        if len(counts) >= threshold:
            spans.append((queue[0], queue[-1]))
    if not spans:
        return []
    return [tuple(events[start : end + 1]) for start, end in _merge_spans(spans)]


def distinct_actor_windows(
    events: Sequence[Event], threshold: int, window: timedelta
) -> list[tuple[Event, ...]]:
    """Windows holding events from >= ``threshold`` distinct actors (spraying)."""
    return distinct_value_windows(events, threshold, window, key=lambda e: e.actor)


def distinct_asset_windows(
    events: Sequence[Event], threshold: int, window: timedelta
) -> list[tuple[Event, ...]]:
    """Windows holding events on >= ``threshold`` distinct assets (lateral movement)."""
    return distinct_value_windows(events, threshold, window, key=lambda e: e.asset_id)
