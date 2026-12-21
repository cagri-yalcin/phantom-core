"""Plugin conformance kit (EK-5).

Every plugin, built-in or third-party, must pass these. The suite is
parametrised over whatever ``discover_plugins`` finds, so a new rule is held to
the contract the moment it is discoverable, with no test to remember to write.

A plugin author can run exactly this suite against their own rule:

    pytest tests/unit/test_plugin_contract.py
"""

from __future__ import annotations

from typing import Any

import pytest

from phantom_core.domain.models import Event, Finding, PluginStatus
from phantom_core.plugins.manager import PluginManager, discover_plugins
from phantom_core.ports import AnalysisContext, AnalysisPlugin
from tests.conftest import BASE_TIME, make_event

pytestmark = pytest.mark.unit

PLUGIN_IDS = sorted(discover_plugins())


@pytest.fixture(params=PLUGIN_IDS)
def plugin(request: pytest.FixtureRequest, settings: dict[str, Any]) -> AnalysisPlugin:
    instance = discover_plugins()[request.param]()
    instance.configure(settings)
    return instance


def _mixed_events() -> list[Event]:
    """A batch that exercises every stage, so each rule sees something it cares about."""
    return [
        *[make_event(f"F{i}", minutes=i) for i in range(4)],
        make_event("S1", minutes=5, event_type="login_success", severity=1),
        *[
            make_event(f"P{i}", minutes=6 + i, event_type="file_changed", severity=3,
                       source="file")
            for i in range(3)
        ],
        make_event("X1", minutes=20, event_type="privilege_change", severity=4, actor="svc"),
    ]


def _ctx(settings: dict[str, Any]) -> AnalysisContext:
    return AnalysisContext(run_id="contract", reference_time=BASE_TIME, settings=settings)


def test_plugin_declares_its_identity(plugin: AnalysisPlugin) -> None:
    assert plugin.plugin_id and plugin.plugin_id != "base"
    assert plugin.version
    assert plugin.rule_ids


def test_plugin_satisfies_the_protocol(plugin: AnalysisPlugin) -> None:
    assert isinstance(plugin, AnalysisPlugin)


def test_empty_input_returns_empty_output(plugin: AnalysisPlugin, settings: dict[str, Any]) -> None:
    assert list(plugin.analyze([], _ctx(settings))) == []


def test_plugin_is_deterministic(plugin: AnalysisPlugin, settings: dict[str, Any]) -> None:
    events = _mixed_events()
    first = [f.finding_id for f in plugin.analyze(events, _ctx(settings))]
    second = [f.finding_id for f in plugin.analyze(events, _ctx(settings))]
    assert first == second


def test_plugin_output_does_not_depend_on_input_order(
    plugin: AnalysisPlugin, settings: dict[str, Any]
) -> None:
    events = _mixed_events()
    forward = sorted(f.finding_id for f in plugin.analyze(events, _ctx(settings)))
    backward = sorted(f.finding_id for f in plugin.analyze(list(reversed(events)), _ctx(settings)))
    assert forward == backward


def test_plugin_does_not_mutate_the_batch(plugin: AnalysisPlugin, settings: dict[str, Any]) -> None:
    events = _mixed_events()
    snapshot = list(events)
    plugin.analyze(events, _ctx(settings))
    assert events == snapshot


def test_every_finding_cites_only_events_it_was_given(
    plugin: AnalysisPlugin, settings: dict[str, Any]
) -> None:
    events = _mixed_events()
    known = {e.event_id for e in events}
    for finding in plugin.analyze(events, _ctx(settings)):
        assert finding.evidence, "a finding with no evidence cannot be investigated"
        assert set(finding.evidence) <= known


def test_finding_ids_are_content_derived(plugin: AnalysisPlugin, settings: dict[str, Any]) -> None:
    """Re-run idempotency (AC-6) depends on this, so it is checked per plugin."""
    for finding in plugin.analyze(_mixed_events(), _ctx(settings)):
        assert finding.finding_id == Finding.make_id(finding.rule_id, finding.evidence)


def test_finding_rule_ids_are_declared(plugin: AnalysisPlugin, settings: dict[str, Any]) -> None:
    for finding in plugin.analyze(_mixed_events(), _ctx(settings)):
        assert finding.rule_id in plugin.rule_ids
        assert finding.plugin == plugin.plugin_id


# ---------------------------------------------------------------- isolation


class _ExplodingPlugin:
    plugin_id = "exploding"
    rule_ids = ("X-1",)
    version = "0.0.1"

    def configure(self, settings: Any) -> None:
        return None

    def analyze(self, events: Any, ctx: Any) -> Any:
        raise RuntimeError("detection logic blew up")


def test_a_failing_plugin_does_not_hide_other_findings(settings: dict[str, Any]) -> None:
    """FR-2.3: one broken rule must not take the whole analysis with it."""
    working = discover_plugins()["failed_login_threshold"]()
    working.configure(settings)
    manager = PluginManager({})

    findings, outcomes = manager.run_all(
        [working, _ExplodingPlugin()], _mixed_events(), _ctx(settings)
    )

    statuses = {o.plugin: o.status for o in outcomes}
    assert statuses["exploding"] is PluginStatus.FAILED
    assert statuses["failed_login_threshold"] is PluginStatus.OK
    assert findings, "the healthy plugin's findings must survive"
    failure = next(o for o in outcomes if o.plugin == "exploding")
    assert failure.error is not None
    assert "detection logic blew up" in failure.error


def test_unknown_plugin_id_is_rejected_with_a_useful_message(settings: dict[str, Any]) -> None:
    from phantom_core.domain.errors import ConfigurationError

    settings["plugins"]["enabled"] = ["does_not_exist"]
    with pytest.raises(ConfigurationError, match="unknown plugin id"):
        PluginManager().select(settings)
