"""Generate labelled synthetic scenarios for the detection-quality harness.

Each scenario holds synthetic events plus the findings a correct detector should
produce. Passing tests say the code runs; these say how *well* it detects, which
is a different question and the one that matters for a detection platform.

All data is synthetic and generated here. Nothing is derived from a real log.

Usage:  python scripts/generate_scenarios.py
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "tests" / "scenarios"
BASE = datetime(2026, 3, 1, 9, 0, tzinfo=timezone.utc)


def event(
    event_id: str,
    offset_seconds: float,
    *,
    source: str = "auth",
    asset_id: str = "LAB-01",
    event_type: str = "login_failed",
    severity: int = 2,
    actor: str = "u1",
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "timestamp": (BASE + timedelta(seconds=offset_seconds))
        .isoformat()
        .replace("+00:00", "Z"),
        "source": source,
        "asset_id": asset_id,
        "event_type": event_type,
        "severity": severity,
        "actor": actor,
    }


def scenario_brute_force() -> dict[str, Any]:
    """Twelve failures in three minutes: unambiguous automation."""
    events = [event(f"BF{i:02d}", i * 15, actor="svc_backup") for i in range(12)]
    return {
        "name": "brute_force",
        "description": "12 failed logins for one actor on one asset within 3 minutes",
        "events": events,
        "expected": [{"rule_id": "P-1", "actor": "svc_backup", "asset_id": "LAB-01"}],
    }


def scenario_password_spraying() -> dict[str, Any]:
    """Eight actors, one failure each: below any per-actor threshold."""
    events = [
        event(f"SP{i:02d}", i * 40, asset_id="LAB-02", actor=f"user{i:02d}")
        for i in range(8)
    ]
    return {
        "name": "password_spraying",
        "description": "8 distinct actors fail once each on one asset within 5 minutes",
        "events": events,
        "expected": [{"rule_id": "P-3", "asset_id": "LAB-02"}],
    }


def scenario_lateral_movement() -> dict[str, Any]:
    """One actor authenticating across three assets."""
    events = [
        event("LM01", 0, event_type="login_success", severity=1, asset_id="LAB-01", actor="adm"),
        event("LM02", 90, event_type="login_success", severity=1, asset_id="LAB-02", actor="adm"),
        event("LM03", 180, event_type="login_success", severity=1, asset_id="LAB-03", actor="adm"),
    ]
    return {
        "name": "lateral_movement",
        "description": "One actor authenticates on three assets in sequence",
        "events": events,
        "expected": [{"rule_id": "P-2", "actor": "adm"}],
    }


def scenario_compromise_chain() -> dict[str, Any]:
    """Failures, then a success, then file activity: the full three stages."""
    events = [
        *[event(f"CC{i:02d}", i * 20, actor="jdoe", asset_id="LAB-04") for i in range(5)],
        event("CC10", 140, event_type="login_success", severity=1, actor="jdoe",
              asset_id="LAB-04"),
        event("CC11", 200, source="file", event_type="file_changed", severity=3,
              actor="jdoe", asset_id="LAB-04"),
        event("CC12", 230, source="file", event_type="file_changed", severity=3,
              actor="jdoe", asset_id="LAB-04"),
        event("CC13", 260, source="file", event_type="privilege_change", severity=4,
              actor="jdoe", asset_id="LAB-04"),
    ]
    return {
        "name": "compromise_chain",
        "description": "5 failures, a success, then post-access file and privilege activity",
        "events": events,
        "expected": [
            {"rule_id": "P-1", "actor": "jdoe", "asset_id": "LAB-04"},
            {"rule_id": "P-4", "actor": "jdoe", "asset_id": "LAB-04"},
            {"rule_id": "P-5", "actor": "jdoe", "asset_id": "LAB-04"},
        ],
    }


def scenario_benign_forgotten_password() -> dict[str, Any]:
    """Two failures then a success: the most common false-positive trap."""
    events = [
        event("FP01", 0, actor="mgonzalez", asset_id="LAB-05"),
        event("FP02", 45, actor="mgonzalez", asset_id="LAB-05"),
        event("FP03", 70, event_type="login_success", severity=1, actor="mgonzalez",
              asset_id="LAB-05"),
    ]
    return {
        "name": "benign_forgotten_password",
        "description": "Two failures below threshold followed by a success; must stay silent",
        "events": events,
        "expected": [],
    }


def scenario_benign_slow_retries() -> dict[str, Any]:
    """Four failures spread over forty minutes: never three inside one window."""
    events = [
        event(f"SR{i:02d}", i * 600, actor="rsingh", asset_id="LAB-06") for i in range(4)
    ]
    return {
        "name": "benign_slow_retries",
        "description": "4 failures 10 minutes apart; no 5-minute window holds 3",
        "events": events,
        "expected": [],
    }


def scenario_benign_file_churn() -> dict[str, Any]:
    """Routine low-severity file activity: volume alone must not fire P-5."""
    events = [
        event(f"FC{i:02d}", i * 30, source="file", event_type="file_changed", severity=1,
              actor="build_agent", asset_id="LAB-07")
        for i in range(8)
    ]
    return {
        "name": "benign_file_churn",
        "description": "8 low-severity file changes by a build agent; must stay silent",
        "events": events,
        "expected": [],
    }


def scenario_mixed_traffic() -> dict[str, Any]:
    """Real detections buried in benign noise, which is where precision is won or lost."""
    events = [
        *[event(f"MX{i:02d}", i * 18, actor="attacker", asset_id="LAB-08") for i in range(10)],
        event("MX20", 300, event_type="login_success", severity=1, actor="alice",
              asset_id="LAB-09"),
        event("MX21", 420, source="app", event_type="error", severity=1, actor="alice",
              asset_id="LAB-09"),
        event("MX22", 600, actor="bob", asset_id="LAB-09"),
        event("MX23", 660, event_type="login_success", severity=1, actor="bob",
              asset_id="LAB-09"),
        event("MX24", 900, source="file", event_type="file_changed", severity=1,
              actor="alice", asset_id="LAB-09"),
    ]
    return {
        "name": "mixed_traffic",
        "description": "One real brute-force burst inside ordinary benign activity",
        "events": events,
        "expected": [{"rule_id": "P-1", "actor": "attacker", "asset_id": "LAB-08"}],
    }




# ---------------------------------------------------------------------------
# Adversarial scenarios.
#
# A harness whose labels were written by the same person as the detector will
# score 1.0 and measure nothing. These scenarios encode cases a real attacker or
# a real office produces, including ones the current rules are known to get
# wrong. They are labelled by what a correct detector *should* do, not by what
# this detector does, so the reported numbers stay honest and the gap is visible
# in TEST_REPORT.md as a known limitation rather than hidden.
# ---------------------------------------------------------------------------


def scenario_slow_brute_force() -> dict[str, Any]:
    """Twenty failures at six-minute intervals: deliberate window evasion.

    No five-minute window ever holds three, so P-1 as written cannot see this.
    Twenty failures against one account is an attack by any reasonable reading,
    so the label expects a detection. P-6 was added to cover it.
    """
    events = [
        event(f"SB{i:02d}", i * 360, actor="svc_deploy", asset_id="LAB-10")
        for i in range(20)
    ]
    return {
        "name": "adversarial_slow_brute_force",
        "description": "20 failures at 6-minute intervals; evades a 5-minute window",
        "events": events,
        "expected": [{"rule_id": "P-6", "actor": "svc_deploy", "asset_id": "LAB-10"}],
    }


def scenario_distributed_spraying() -> dict[str, Any]:
    """Ten actors split across three assets: under the per-asset threshold everywhere.

    Each asset sees three or four distinct actors, below the configured five, so
    P-3 stays silent. Spraying across a fleet is the normal shape of the attack,
    so the label expects a detection. P-7 was added to cover it.
    """
    events = []
    index = 0
    for asset_number, actor_count in (("LAB-11", 4), ("LAB-12", 3), ("LAB-13", 3)):
        for _ in range(actor_count):
            events.append(
                event(
                    f"DS{index:02d}",
                    index * 25,
                    asset_id=asset_number,
                    actor=f"spray{index:02d}",
                )
            )
            index += 1
    return {
        "name": "adversarial_distributed_spraying",
        "description": "10 actors sprayed across 3 assets, each below the per-asset threshold",
        "events": events,
        "expected": [{"rule_id": "P-7"}],
    }


def scenario_shared_terminal_monday_morning() -> dict[str, Any]:
    """Six people mistyping on one shared terminal: the classic false positive.

    Indistinguishable from spraying by actor count alone. What separates it is
    that each actor then succeeds on the same asset, which is the signal the
    suppression heuristic uses.
    """
    events = [
        event(f"ST{i:02d}", i * 45, asset_id="LAB-14", actor=f"staff{i:02d}", severity=1)
        for i in range(6)
    ]
    events.extend(
        event(
            f"ST1{i}",
            300 + i * 40,
            asset_id="LAB-14",
            actor=f"staff{i:02d}",
            event_type="login_success",
            severity=1,
        )
        for i in range(6)
    )
    return {
        "name": "adversarial_shared_terminal",
        "description": "6 staff mistype once each on a shared terminal, then all succeed",
        "events": events,
        "expected": [],
    }


def scenario_threshold_shared_terminal() -> dict[str, Any]:
    """The realistic shared terminal: not everybody comes back.

    In the scenario above all six succeed, so any success ratio up to 1.0 passes
    and the setting was never measured (EK-19). Here two of ten give up.
    """
    events = [
        event(f"TT{i:02d}", i * 25, asset_id="LAB-15", actor=f"shift{i:02d}", severity=1)
        for i in range(10)
    ]
    events.extend(
        event(
            f"TT1{i}",
            260 + i * 30,
            asset_id="LAB-15",
            actor=f"shift{i:02d}",
            event_type="login_success",
            severity=1,
        )
        for i in range(8)
    )
    return {
        "name": "threshold_shared_terminal",
        "description": "10 staff mistype on a shared terminal, 8 then succeed, 2 give up",
        "events": events,
        "expected": [],
    }


def scenario_threshold_spray_with_hits() -> dict[str, Any]:
    """The other side of the same setting: spraying that guesses some passwords."""
    events = [
        event(f"TS{i:02d}", i * 25, asset_id="LAB-16", actor=f"target{i:02d}") for i in range(10)
    ]
    events.extend(
        event(
            f"TS1{i}",
            260 + i * 30,
            asset_id="LAB-16",
            actor=f"target{i:02d}",
            event_type="login_success",
            severity=1,
        )
        for i in range(3)
    )
    return {
        "name": "threshold_spray_with_hits",
        "description": "10 accounts sprayed on one asset, 3 of them guessed",
        "events": events,
        "expected": [{"rule_id": "P-3", "asset_id": "LAB-16"}],
    }


def scenario_threshold_habitual_rounds() -> dict[str, Any]:
    """An operator who visits the same three machines all day is not moving laterally."""
    events = [
        event(
            f"TH{r}{a}",
            r * 1800 + a * 120,
            asset_id=f"LAB-2{a}",
            actor="operator",
            event_type="login_success",
            severity=1,
        )
        for r in range(4)
        for a in range(3)
    ]
    return {
        "name": "threshold_habitual_rounds",
        "description": "One operator logs in to the same 3 machines every half hour, 4 rounds",
        "events": events,
        "expected": [],
    }


def scenario_threshold_lateral_twice() -> dict[str, Any]:
    """Lateral movement where each machine is entered twice, as with a shell and a copy."""
    events = [
        event(
            f"TL{a}{n}",
            a * 150 + n * 20,
            asset_id=f"LAB-3{a}",
            actor="stolen_adm",
            event_type="login_success",
            severity=1,
        )
        for a in range(3)
        for n in range(2)
    ]
    return {
        "name": "threshold_lateral_twice",
        "description": "One actor enters 3 machines it never used, twice each",
        "events": events,
        "expected": [{"rule_id": "P-2", "actor": "stolen_adm"}],
    }


def scenario_distributed_guessing() -> dict[str, Any]:
    """One account failing across nine machines; no single machine stands out."""
    events = [
        event(f"EH{i:02d}", i * 20, asset_id=f"LAB-4{i % 9}", actor="administrator")
        for i in range(18)
    ]
    return {
        "name": "distributed_guessing",
        "description": "18 guesses at one account in 6 minutes, spread over 9 machines",
        "events": events,
        "expected": [{"rule_id": "P-8", "actor": "administrator"}],
    }


def scenario_slow_spraying() -> dict[str, Any]:
    """Fifteen accounts failing on one asset, spread over 25 minutes."""
    events = [
        event(f"ES{i:02d}", i * 100, asset_id="LAB-50", actor=f"person{i:02d}") for i in range(15)
    ]
    return {
        "name": "slow_spraying",
        "description": "15 accounts tried once each on one asset, 100 seconds apart",
        "events": events,
        "expected": [{"rule_id": "P-9", "asset_id": "LAB-50"}],
    }


def scenario_benign_monday_server() -> dict[str, Any]:
    """A busy server on Monday: 24 people mistype within two hours, all but three get in."""
    events = []
    for i in range(24):
        actor = f"colleague{i:02d}"
        events.append(event(f"BM{i:02d}", i * 280, asset_id="LAB-51", actor=actor, severity=1))
        if i % 8:
            events.append(
                event(
                    f"BM{i:02d}B",
                    i * 280 + 20,
                    asset_id="LAB-51",
                    actor=actor,
                    event_type="login_success",
                    severity=1,
                )
            )
    return {
        "name": "benign_monday_server",
        "description": "24 people mistype once on one server over two hours, 21 then log in",
        "events": events,
        "expected": [],
    }


SCENARIOS = (
    scenario_brute_force,
    scenario_password_spraying,
    scenario_lateral_movement,
    scenario_compromise_chain,
    scenario_benign_forgotten_password,
    scenario_benign_slow_retries,
    scenario_benign_file_churn,
    scenario_mixed_traffic,
    scenario_slow_brute_force,
    scenario_distributed_spraying,
    scenario_shared_terminal_monday_morning,
    scenario_threshold_shared_terminal,
    scenario_threshold_spray_with_hits,
    scenario_threshold_habitual_rounds,
    scenario_threshold_lateral_twice,
    scenario_distributed_guessing,
    scenario_slow_spraying,
    scenario_benign_monday_server,
)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    total_events = 0
    total_expected = 0
    for factory in SCENARIOS:
        payload = factory()
        path = OUTPUT_DIR / f"{payload['name']}.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        total_events += len(payload["events"])
        total_expected += len(payload["expected"])
        print(
            f"{payload['name']:28s} {len(payload['events']):3d} events, "
            f"{len(payload['expected'])} expected finding(s)"
        )
    print(f"\n{len(SCENARIOS)} scenarios, {total_events} events, {total_expected} labels")


if __name__ == "__main__":
    main()
