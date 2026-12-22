"""The plugin contract as a check anyone can run (EK-23).

The repository's own test suite holds built-in rules to this contract, but a rule
shipped in its own package cannot use a test file that lives in this repository.
``phantom-core plugins check ID`` and :func:`check_plugin` can.

A passing check means the rule behaves: it is repeatable, does not depend on the
order of its input and proves what it claims. It says nothing about whether the
rule detects anything useful; labelled scenarios measure that.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone

from phantom_core.domain.models import Event, Finding
from phantom_core.ports import AnalysisContext, AnalysisPlugin

_START = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


def sample_events() -> list[Event]:
    """A small day with every kind of event the data contract names."""
    events: list[Event] = []

    def add(minutes: float, source: str, asset: str, kind: str, severity: int, actor: str) -> None:
        stamp = _START + timedelta(minutes=minutes)
        events.append(Event(f"E{len(events):03d}", stamp, source, asset, kind, severity, actor))

    for i in range(20):
        add(i * 0.5, "auth", "LAB-01", "login_failed", 2, "u1")
        add(i * 3, "auth", f"LAB-{i % 4:02d}", "login_failed", 2, f"spray{i}")
        add(90 + i * 0.2, "app", "LAB-02", "error", 3, "svc")
    add(11, "auth", "LAB-01", "login_success", 1, "u1")
    for i in range(6):
        add(12 + i, "file", "LAB-01", "file_changed", 3, "u1")
        add(200 + i, "auth", f"LAB-1{i}", "login_success", 1, "rover")
    add(19, "file", "LAB-01", "privilege_change", 4, "u1")
    # An event type outside the known list is kept, not rejected (Q-3).
    add(300, "app", "LAB-03", "something_new", 0, "u2")
    return events


def check_plugin(
    factory: Callable[[], AnalysisPlugin], settings: Mapping[str, object]
) -> tuple[str, ...]:
    """Every way the plugin breaks the contract, in plain words. Empty means none."""
    problems: list[str] = []
    made: object = factory()
    if not isinstance(made, AnalysisPlugin):
        return ("it lacks part of the interface: plugin_id, rule_ids, version, configure, analyze",)
    probe: AnalysisPlugin = made
    if not probe.plugin_id or probe.plugin_id == "base":
        problems.append("plugin_id is not set")
    if not probe.version:
        problems.append("version is not set; it is part of the run fingerprint")
    if not probe.rule_ids or type(probe.rule_ids) is not tuple:
        problems.append("rule_ids must be a tuple with at least one id")

    def run(events: Sequence[Event], config: Mapping[str, object]) -> tuple[Finding, ...]:
        plugin = factory()
        plugin.configure(config)
        context = AnalysisContext(run_id="check", reference_time=_START, settings=config)
        return tuple(plugin.analyze(events, context))

    events = sample_events()
    before = list(events)
    try:
        first = run(events, settings)
        if events != before:
            problems.append("it changed the list of events it was given")
            events = list(before)
        if run((), settings):
            problems.append("it reports findings for no events at all")
        run(events, {})  # settings may be missing; a rule needs its own defaults
        if _keys(run(events, settings)) != _keys(first):
            problems.append("two runs over the same events differ")
        if _keys(run(events[::-1], settings)) != _keys(first):
            problems.append("the result depends on the order of the events")
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        return (*problems, f"it raised {type(exc).__name__}: {exc}")

    known = {e.event_id for e in events}
    for finding in first:
        name = f"finding {finding.finding_id!r}"
        if not finding.evidence:
            problems.append(f"{name} has no evidence")
        if not set(finding.evidence) <= known:
            problems.append(f"{name} names evidence that is not in the input")
        if finding.rule_id not in probe.rule_ids:
            problems.append(f"{name} uses rule {finding.rule_id}, which rule_ids does not declare")
        if finding.plugin != probe.plugin_id:
            problems.append(f"{name} names plugin {finding.plugin!r}, not {probe.plugin_id!r}")
        if finding.finding_id != Finding.make_id(finding.rule_id, finding.evidence):
            problems.append(f"{name}: the id must come from Finding.make_id(rule_id, evidence)")
    if len({f.finding_id for f in first}) != len(first):
        problems.append("two findings share one id")
    return tuple(dict.fromkeys(problems))


def _keys(findings: Sequence[Finding]) -> list[tuple[str, str, tuple[str, ...], str]]:
    return sorted((f.finding_id, f.title, f.evidence, repr(f.details)) for f in findings)
