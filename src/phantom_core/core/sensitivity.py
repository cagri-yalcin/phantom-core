"""How much do the findings depend on where a threshold is set? (EK-19, ADR-16)

Every threshold is a choice somebody made. This answers the obvious question
about it on the reader's own data: at which nearby value would a finding appear
or vanish? A finding that vanishes when a threshold moves by one deserves a
closer look than one that survives doubling it.

Finding ids are derived from the evidence, and a different threshold can widen
or narrow the evidence of the same detection. So two findings count as the same
one when the rule is the same and they share at least one event, not when their
ids match.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import ConfigurationError
from phantom_core.domain.models import AnalysisResult, Finding
from phantom_core.ingest.collector import DataCollector
from phantom_core.ports import AnalysisRepository, EventSource

MAX_VALUES = 50


class _NoStorage:
    """``evaluate`` promises not to touch storage; this holds it to that."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"a hypothetical analysis tried to use storage: {name}")


@dataclass(frozen=True, slots=True)
class Outcome:
    """What one value of one setting would have produced."""

    value: float
    findings: int
    lost: tuple[Finding, ...]
    new: tuple[Finding, ...]
    level_changes: int

    @property
    def same(self) -> bool:
        return not (self.lost or self.new or self.level_changes)

    def summary(self) -> str:
        parts = [f"{sign}{n} {rule}" for sign, group in (("-", self.lost), ("+", self.new))
                 for rule, n in sorted(Counter(f.rule_id for f in group).items())]
        if self.level_changes:
            parts.append(f"{self.level_changes} other risk level(s)")
        return f"at {self.value:g}: {', '.join(parts)}"


@dataclass(frozen=True, slots=True)
class SettingStudy:
    key: str
    current: float
    outcomes: tuple[Outcome, ...]  # ascending by value, the current one included

    def _stable_span(self) -> tuple[int, int]:
        at = next(i for i, o in enumerate(self.outcomes) if o.value == self.current)
        low = high = at
        while low > 0 and self.outcomes[low - 1].same:
            low -= 1
        while high + 1 < len(self.outcomes) and self.outcomes[high + 1].same:
            high += 1
        return low, high

    @property
    def stable_range(self) -> tuple[float, float]:
        """Tried values around the current one that give the same findings, without a gap."""
        low, high = self._stable_span()
        return self.outcomes[low].value, self.outcomes[high].value

    def first_changes(self) -> tuple[Outcome, ...]:
        """The nearest value below and above that changes something."""
        low, high = self._stable_span()
        return (*self.outcomes[max(0, low - 1) : low], *self.outcomes[high + 1 : high + 2])


@dataclass(frozen=True, slots=True)
class Study:
    events: int
    findings: int
    settings: tuple[SettingStudy, ...]

    def as_dict(self) -> dict[str, Any]:
        def brief(findings: Iterable[Finding]) -> list[dict[str, str]]:
            return [{"rule_id": f.rule_id, "title": f.title} for f in findings]

        return {
            "events": self.events,
            "findings": self.findings,
            "settings": [
                {
                    "key": s.key,
                    "current": s.current,
                    "stable_range": list(s.stable_range),
                    "outcomes": [
                        {
                            "value": o.value,
                            "findings": o.findings,
                            "lost": brief(o.lost),
                            "new": brief(o.new),
                            "level_changes": o.level_changes,
                        }
                        for o in s.outcomes
                    ],
                }
                for s in self.settings
            ],
        }


def sweep(
    source: EventSource,
    settings: Mapping[str, Any],
    keys: Sequence[str],
    values: Sequence[float] | None = None,
    *,
    progress: Callable[[str], None] | None = None,
) -> Study:
    """Vary one setting at a time, everything else left alone."""
    ingest_cfg = settings.get("ingest")
    reject = isinstance(ingest_cfg, Mapping) and bool(ingest_cfg.get("reject_unknown_event_type"))
    # Every setting is checked before the first analysis, which may take a while.
    plan = [(key, _current(settings, key), _values(settings, key, values)) for key in keys]
    ingest = DataCollector(reject_unknown_event_type=reject).collect(source)
    engine = AnalysisEngine(cast(AnalysisRepository, _NoStorage()))

    def analyse(config: Mapping[str, Any], label: str) -> AnalysisResult:
        result = engine.evaluate(ingest, config)
        # A crashed rule finds nothing, which must not pass for "no longer found".
        for run in result.plugin_runs:
            if run.error:
                raise ConfigurationError(f"{label}: plugin {run.plugin} failed: {run.error}")
        return result

    base = analyse(settings, "current settings").findings
    studies = []
    for key, current, candidates in plan:
        if progress:
            progress(key)
        outcomes = []
        for value in candidates:
            found = base
            if value != current:
                found = analyse(_with(settings, key, value), f"{key}={value:g}").findings
            outcomes.append(_compare(value, base, found))
        studies.append(SettingStudy(key, current, tuple(outcomes)))
    return Study(len(ingest.events), len(base), tuple(studies))


def numeric_keys(settings: Mapping[str, Any], section: str = "correlation") -> list[str]:
    """Every number directly under a section: the detection thresholds."""
    node = settings.get(section)
    if not isinstance(node, Mapping):
        return []
    return [f"{section}.{key}" for key, value in node.items() if _is_number(value)]


def nearby_values(current: float) -> list[float]:
    """Half to double, closer together near the current value."""
    if isinstance(current, int):
        if current <= 20:
            steps = {current // 2, *range(current - 3, current + 4), current * 2}
        else:
            steps = {round(current * f) for f in (0.5, 0.67, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 2)}
        return sorted({v for v in steps if v >= 1} | {current})
    return sorted({round(current * f, 6) for f in (0.5, 0.67, 0.8, 0.9, 1.1, 1.25, 1.5, 2)}
                  | {current})


def _compare(value: float, base: Sequence[Finding], found: Sequence[Finding]) -> Outcome:
    lost = tuple(f for f in base if _closest(f, found) is None)
    new = tuple(f for f in found if _closest(f, base) is None)
    changed = sum(1 for f in base if (m := _closest(f, found)) and _level(m) != _level(f))
    return Outcome(value, len(found), lost, new, changed)


def _closest(finding: Finding, others: Iterable[Finding]) -> Finding | None:
    """The finding of the same rule that shares the most events, if any does."""
    evidence = set(finding.evidence)
    shared, best = 0, None
    for other in others:
        if other.rule_id != finding.rule_id:
            continue
        overlap = len(evidence.intersection(other.evidence))
        if overlap > shared:
            shared, best = overlap, other
    return best


def _level(finding: Finding) -> str:
    return finding.risk.level.value if finding.risk else ""


def _values(
    settings: Mapping[str, Any], key: str, values: Sequence[float] | None
) -> list[float]:
    current = _current(settings, key)
    if values is None:
        low, high = _bounds(settings, key)
        return [v for v in nearby_values(current) if low <= v <= high or v == current]
    if len(values) > MAX_VALUES:
        raise ConfigurationError(f"at most {MAX_VALUES} values at a time")
    for value in values:
        if not _is_number(value):
            raise ConfigurationError(f"{key}: values must be finite numbers")
        if isinstance(current, int) and not isinstance(value, int):
            raise ConfigurationError(f"{key} takes whole numbers, got {value:g}")
    return sorted({*values, current})


def _bounds(settings: Mapping[str, Any], key: str) -> tuple[float, float]:
    """The range the API accepts for this setting is also the range worth trying."""
    api = settings.get("api")
    allowed = api.get("allowed_overrides") if isinstance(api, Mapping) else None
    limits = allowed.get(key) if isinstance(allowed, Mapping) else None
    if isinstance(limits, (list, tuple)) and len(limits) == 2 and all(map(_is_number, limits)):
        return limits[0], limits[1]
    return -math.inf, math.inf


def _current(settings: Mapping[str, Any], key: str) -> float:
    node: Any = settings
    for part in key.split("."):
        node = node.get(part) if isinstance(node, Mapping) else None
    if not _is_number(node):
        raise ConfigurationError(f"'{key}' is not a number in the configuration")
    return node  # type: ignore[no-any-return]


def _with(settings: Mapping[str, Any], key: str, value: float) -> dict[str, Any]:
    head, _, rest = key.partition(".")
    copy = dict(settings)
    copy[head] = _with(copy[head], rest, value) if rest else value
    return copy


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    )
