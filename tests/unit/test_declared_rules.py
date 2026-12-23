"""Rules written in the configuration (ADR-21)."""

from __future__ import annotations

import copy
import random
from datetime import timedelta
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from phantom_core.domain.errors import ConfigurationError
from phantom_core.domain.models import Event
from phantom_core.plugins.builtin.failed_login_threshold import FailedLoginThresholdPlugin
from phantom_core.plugins.builtin.sustained_pressure import SustainedPressurePlugin
from phantom_core.plugins.conformance import check_plugin, sample_events
from phantom_core.plugins.declared import DeclaredPlugin, declared_plugins, read_rules
from phantom_core.plugins.manager import PluginManager
from phantom_core.ports import AnalysisContext
from tests.conftest import BASE_TIME, REPO_ROOT, make_event

pytestmark = pytest.mark.unit

LOGIN: dict[str, Any] = {"id": "C-1", "title": "T", "where": {"event_type": "login_failed"}}


def plugin(**changes: Any) -> DeclaredPlugin:
    (made,) = declared_plugins({"custom_rules": [{**LOGIN, **changes}]})
    return made


def evidence(made: Any, events: list[Event], settings: dict[str, Any] | None = None) -> set[Any]:
    made.configure(settings or {})
    context = AnalysisContext("t", BASE_TIME, settings or {})
    return {f.evidence for f in made.analyze(events, context)}


def at(hour: int, minute: int = 0, day: int = 1, **more: Any) -> Event:
    event = make_event(f"E{day}-{hour}-{minute}", **more)
    stamp = BASE_TIME.replace(day=day, hour=hour, minute=minute)
    return Event(event.event_id, stamp, event.source, event.asset_id, event.event_type,
                 event.severity, event.actor)


# ---- the same answer as the rules written in Python -------------------------

traffic = st.lists(
    st.tuples(
        st.integers(0, 9000), st.sampled_from(["a", "b"]), st.sampled_from(["X", "Y"]),
        st.sampled_from(["login_failed", "login_failed", "login_success"]),
    ),
    max_size=70,
)


@given(traffic)
@hypothesis_settings(max_examples=150, deadline=None)
def test_p1_and_p6_can_be_written_down_and_find_the_same(rows: list[Any]) -> None:
    events = [
        Event(f"E{i:03d}", BASE_TIME + timedelta(seconds=s), "auth", asset, kind, 2, actor)
        for i, (s, actor, asset, kind) in enumerate(rows)
    ]
    p1 = plugin(at_least=3, within_seconds=300)
    assert evidence(p1, events) == evidence(FailedLoginThresholdPlugin(), events)
    p6 = plugin(at_least=15, within_seconds=7200)
    assert evidence(p6, events) == evidence(SustainedPressurePlugin(), events)


# ---- what counts ------------------------------------------------------------


def test_patterns_lists_severity_and_exceptions() -> None:
    made = plugin(
        where={"event_type": "login_*", "actor": ["admin*", "root"], "min_severity": 2},
        **{"except": {"asset_id": "BACKUP-*", "actor": "admin-bot"}},
    )
    counted = [
        make_event("1", actor="admin1"),
        make_event("2", actor="root"),
        # All parts of an exception have to hold, as in "where".
        make_event("3", actor="admin-bot"),
        make_event("4", actor="root", asset_id="BACKUP-1"),
    ]
    not_counted = [
        make_event("5", actor="Admin1"),  # names are compared exactly
        make_event("6", actor="superroot"),
        make_event("7", actor="root", severity=1),
        make_event("8", actor="root", event_type="error"),
        make_event("9", actor="admin-bot", asset_id="BACKUP-1"),
    ]
    assert [e for e in counted + not_counted if made.rule.counts(e)] == counted


@pytest.mark.parametrize(
    ("hour", "minute", "night"),
    [(18, 59, False), (19, 0, True), (23, 0, True), (2, 59, True), (3, 0, False), (10, 0, False)],
)
def test_a_night_over_midnight_in_istanbul(hour: int, minute: int, night: bool) -> None:
    """22:00-06:00 at +03:00 is 19:00-03:00 in the events, which are UTC."""
    made = plugin(where={"hours": "22:00-06:00", "utc_offset": "+03:00"})
    assert made.rule.counts(at(hour, minute)) is night


def test_the_day_is_the_local_one() -> None:
    made = plugin(where={"days": ["sat", "sun"], "utc_offset": "+03:00"})
    # 1 January 2026 is a Thursday; Friday 21:30 UTC is Saturday 00:30 in Istanbul.
    assert [made.rule.counts(at(h, m, d)) for h, m, d in
            ((20, 59, 2), (21, 30, 2), (20, 59, 4), (21, 0, 4))] == [False, True, True, False]
    west = plugin(where={"hours": "00:00-01:00", "utc_offset": "-05:30"})
    assert west.rule.counts(at(5, 45)) and not west.rule.counts(at(6, 30))


def test_distinct_counts_values_and_not_events() -> None:
    made = plugin(group_by=["actor"], distinct={"asset_id": 3}, within_seconds=600)
    same = [make_event(f"S{i}", minutes=i) for i in range(9)]
    assert evidence(made, same) == set()
    spread = [make_event(f"D{i}", minutes=i, asset_id=f"LAB-{i}") for i in range(3)]
    assert evidence(made, spread) == {("D0", "D1", "D2")}
    slow = [make_event(f"D{i}", minutes=i * 6, asset_id=f"LAB-{i}") for i in range(3)]
    assert evidence(made, slow) == set()
    (finding,) = made.analyze(spread, AnalysisContext("t", BASE_TIME, {}))
    assert finding.title == "T: 3 events, 3 different asset_id within 120s (actor 'u1')"
    assert finding.details["distinct_asset_id"] == 3


def test_without_groups_everything_is_one_group() -> None:
    made = plugin(group_by=[], distinct={"actor": 2})
    events = [make_event("1", actor="a", asset_id="X"), make_event("2", actor="b", asset_id="Y")]
    assert evidence(made, events) == {("1", "2")}


# ---- the contract -----------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {}, {"at_least": 3}, {"group_by": [], "distinct": {"actor": 5}},
        {"where": {"event_type": "*"}}, {"where": {"min_severity": 0}, "group_by": ["source"]},
        {"where": {"hours": "00:00-12:00", "utc_offset": "+00:00"}},
    ],
)
def test_a_written_rule_keeps_the_plugin_contract(
    changes: dict[str, Any], settings: dict[str, Any]
) -> None:
    assert plugin(**changes).analyze(sample_events(), AnalysisContext("t", BASE_TIME, {}))
    assert check_plugin(lambda: plugin(**changes), settings) == ()


def test_every_rule_is_isolated_like_a_plugin(
    settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings["custom_rules"] = [LOGIN, {**LOGIN, "id": "C-2"}]
    manager = PluginManager()
    plugins = manager.select(settings)
    assert [p.plugin_id for p in plugins][-2:] == ["custom_rules:C-1", "custom_rules:C-2"]

    def broken(*_: Any) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(plugins[-2], "analyze", broken)
    _, runs = manager.run_all(
        plugins, sample_events(), AnalysisContext("t", BASE_TIME, settings)
    )
    states = {r.plugin: r.status.value for r in runs}
    assert states.pop("custom_rules:C-1") == "failed"
    assert set(states.values()) == {"ok"}


def test_the_version_follows_the_content() -> None:
    first = plugin(at_least=3)
    assert plugin(at_least=3).version == first.version
    assert plugin(at_least=4).version != first.version


# ---- mistakes ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"id": "P-1"}, "P- belongs to the built-in rules"),
        ({"id": 7}, "id must look like"),
        ({"title": ""}, "title must be"),
        ({"title": "a\x1b[2J"}, "cannot be printed"),
        ({"where": {}}, "where must name at least one"),
        ({"where": None}, "where must name at least one"),
        ({"where": {"event_typ": "error"}}, "did you mean event_type?"),
        ({"wher": {}}, "did you mean where?"),
        ({"prior": 5}, "unknown key prior"),
        ({"where": {"event_type": "login_fail"}}, "can never match"),
        ({"where": {"event_type": "something_new"}}, "can never match"),
        ({"where": {"actor": 1001}}, "put numbers in quotes"),
        ({"where": {"actor": []}}, "must be a text"),
        ({"where": {"actor": ["a", ""]}}, "must be a text"),
        ({"where": {"min_severity": 5}}, "from 0 to 4"),
        ({"where": {"min_severity": True}}, "from 0 to 4"),
        ({"where": {"hours": "22:00-06:00"}}, "need utc_offset"),
        ({"where": {"actor": "a", "utc_offset": "+03:00"}}, "does nothing without"),
        ({"where": {"hours": "22:00-06:00", "utc_offset": 180}}, "in quotes"),
        ({"where": {"hours": "22:00-22:00", "utc_offset": "+03:00"}}, "must look like"),
        ({"where": {"hours": "25:00-06:00", "utc_offset": "+03:00"}}, "must look like"),
        ({"where": {"days": ["Saturday"], "utc_offset": "+03:00"}}, "days must be a list"),
        ({"group_by": "actor"}, "group_by must be a list"),
        ({"group_by": ["user"]}, "group_by must be a list"),
        ({"at_least": 0}, "at_least must be"),
        ({"at_least": 3, "distinct": {"source": 2}}, "cannot be used together"),
        ({"distinct": {"actor": 2}}, "always 1"),
        ({"distinct": {"user": 2}}, "distinct must be one of"),
        ({"distinct": 5}, "must name one field"),
        ({"distinct": {"source": 1}}, "from 2"),
        ({"within_seconds": "300"}, "within_seconds must be"),
        ({"except": {}}, "except must name"),
    ],
)
def test_a_mistake_is_named_and_never_ignored(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match="C-1|rule 1") as caught:
        read_rules([{**LOGIN, **changes}])
    assert message in str(caught.value)


def test_all_mistakes_come_in_one_message() -> None:
    with pytest.raises(ConfigurationError) as caught:
        read_rules([{**LOGIN, "at_least": 0, "x": 1}, "text", LOGIN, LOGIN])
    text = str(caught.value)
    assert "at_least" in text and "unknown key x" in text
    assert "rule 2: must be a mapping" in text and "C-1: the id is used twice" in text


@pytest.mark.parametrize("raw", ["C-1", {"id": "C-1"}, [LOGIN] * 101])
def test_the_section_itself(raw: object) -> None:
    with pytest.raises(ConfigurationError):
        read_rules(raw)


@pytest.mark.parametrize("key", ["custom_rule", "custom-rules", "costum_rules"])
def test_a_misspelt_section_is_not_silence(key: str) -> None:
    with pytest.raises(ConfigurationError, match="did you mean custom_rules"):
        declared_plugins({key: [LOGIN]})


def test_the_reader_never_fails_in_another_way() -> None:
    """Whatever YAML can hold: rules or one kind of error, nothing else."""
    rng = random.Random(7)
    base = {
        **LOGIN, "group_by": ["actor"], "distinct": {"asset_id": 2}, "within_seconds": 60,
        "except": {"actor": ["x"], "hours": "22:00-06:00", "utc_offset": "+03:00"},
    }
    junk: list[Any] = [None, 0, -1, 1.5, True, "", "x", [], [None], {}, {"a": 1}, [[1]], {1: 2}]
    for _ in range(1500):
        rule = copy.deepcopy(base)
        target = rng.choice([rule, rule["except"], rule["where"], rule["distinct"]])
        target[rng.choice([*target, "new"])] = rng.choice(junk)
        try:
            read_rules([rule])
        except ConfigurationError:
            continue


def test_the_example_in_the_shipped_configuration_works() -> None:
    text = (REPO_ROOT / "config" / "default.yaml").read_text(encoding="utf-8")
    block = text[text.index("# custom_rules:"): text.index("\nstorage:")]
    lines = [line.removeprefix("#").removeprefix(" ") for line in block.strip().splitlines()]
    shown = yaml.safe_load("\n".join(lines))
    assert [p.rule.rule_id for p in declared_plugins(shown)] == ["C-1", "C-2"]
    assert "custom_rules" not in yaml.safe_load(text)
