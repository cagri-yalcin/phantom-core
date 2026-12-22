"""Numbers about the platform itself, in the Prometheus text format (ADR-19).

Logs answer "what happened to this run?"; these answer "is the service well?".
Written by hand because the format is a page long and the three metric types
needed here are small; a parser and ``promtool`` check the result in the tests.

Two rules keep a scrape safe:

* No value from an event file becomes a label. Actor and asset names would hand
  the contents of the logs to whoever may read the monitoring, and every new
  name would create a new time series.
* Every label has a known, small set of values. The path label is the route
  template, never the path that was asked for.
"""

from __future__ import annotations

import math
import threading
from bisect import bisect_left
from collections.abc import Callable, Mapping

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

#: Seconds. The analysis limit is 60 s (NFR-3), so a bucket ends exactly there.
REQUEST_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 10.0)
WORK_BUCKETS = (0.01, 0.05, 0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0)

Labels = tuple[tuple[str, str], ...]


def _labels(labels: Mapping[str, str]) -> Labels:
    return tuple(sorted(labels.items()))


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _series(name: str, labels: Labels, value: float) -> str:
    inside = ",".join(f'{key}="{_escape(text)}"' for key, text in labels)
    shown = repr(value) if value != int(value) else str(int(value))
    return f"{name}{{{inside}}} {shown}" if inside else f"{name} {shown}"


class Counter:
    kind = "counter"

    def __init__(self, name: str, help_text: str, lock: threading.Lock) -> None:
        self.name, self.help, self._lock = name, help_text, lock
        self._values: dict[Labels, float] = {}

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        if amount < 0:
            raise ValueError("a counter only goes up")
        key = _labels(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def lines(self) -> list[str]:
        return [_series(self.name, key, value) for key, value in sorted(self._values.items())]


class Gauge:
    """A value read at the moment of the scrape."""

    kind = "gauge"

    def __init__(self, name: str, help_text: str, read: Callable[[], float]) -> None:
        self.name, self.help, self._read = name, help_text, read

    def lines(self) -> list[str]:
        return [_series(self.name, (), float(self._read()))]


class Histogram:
    kind = "histogram"

    def __init__(
        self, name: str, help_text: str, buckets: tuple[float, ...], lock: threading.Lock
    ) -> None:
        self.name, self.help, self._buckets, self._lock = name, help_text, buckets, lock
        self._counts: dict[Labels, list[int]] = {}
        self._sums: dict[Labels, float] = {}

    def observe(self, value: float, **labels: str) -> None:
        if not math.isfinite(value) or value < 0:
            return
        key = _labels(labels)
        with self._lock:
            counts = self._counts.setdefault(key, [0] * (len(self._buckets) + 1))
            counts[bisect_left(self._buckets, value)] += 1
            self._sums[key] = self._sums.get(key, 0.0) + value

    def lines(self) -> list[str]:
        out = []
        for key, counts in sorted(self._counts.items()):
            total = 0
            for limit, count in zip((*self._buckets, math.inf), counts, strict=True):
                total += count
                edge = "+Inf" if limit == math.inf else repr(limit)
                out.append(_series(f"{self.name}_bucket", (*key, ("le", edge)), total))
            out.append(_series(f"{self.name}_sum", key, self._sums[key]))
            out.append(_series(f"{self.name}_count", key, total))
        return out


Family = Counter | Gauge | Histogram


class Metrics:
    """One set per application, so two apps in one process never share numbers."""

    def __init__(self, version: str) -> None:
        self._lock = threading.Lock()
        self._gauges: list[Gauge] = []
        self.build = Counter(
            "phantom_core_build_info", "Always 1; the version is a label.", self._lock
        )
        self.build.inc(version=version)
        self.build.kind = "gauge"  # a constant, not something that is counted
        self.requests = Counter(
            "phantom_core_http_requests_total", "HTTP requests by route and status.", self._lock
        )
        self.request_seconds = Histogram(
            "phantom_core_http_request_duration_seconds",
            "Time to answer an HTTP request.",
            REQUEST_BUCKETS,
            self._lock,
        )
        self.jobs = Counter(
            "phantom_core_analysis_jobs_total",
            "Finished analysis jobs; error_code is empty for a completed one.",
            self._lock,
        )
        self.job_seconds = Histogram(
            "phantom_core_analysis_duration_seconds",
            "Time one analysis job took, without waiting in the queue.",
            WORK_BUCKETS,
            self._lock,
        )
        self.stage_seconds = Histogram(
            "phantom_core_analysis_stage_duration_seconds",
            "Time per pipeline stage.",
            WORK_BUCKETS,
            self._lock,
        )
        self.events = Counter(
            "phantom_core_events_total", "Input records by what became of them.", self._lock
        )
        self.findings = Counter(
            "phantom_core_findings_total", "Findings by rule and risk level.", self._lock
        )

    def gauge(self, name: str, help_text: str, read: Callable[[], float]) -> None:
        self._gauges.append(Gauge(name, help_text, read))

    def render(self) -> str:
        # Outside the lock: a gauge may ask the database, and a slow answer must
        # not hold up every request that wants to count itself.
        read: list[tuple[Family, list[str]]] = [(g, g.lines()) for g in self._gauges]
        stored: tuple[Family, ...] = (
            self.build, self.requests, self.request_seconds, self.jobs, self.job_seconds,
            self.stage_seconds, self.events, self.findings,
        )
        with self._lock:
            read = [(family, family.lines()) for family in stored] + read
        out: list[str] = []
        for family, lines in read:
            if lines:
                out.append(f"# HELP {family.name} {family.help}")
                out.append(f"# TYPE {family.name} {family.kind}")
                out.extend(lines)
        return "\n".join(out) + "\n"
