"""Performance benchmark for NFR-3: 100,000 events processed in under 60 seconds.

Generates a deterministic synthetic day of traffic - ordinary users logging in to
several machines, the occasional typo, routine file churn - and buries a handful
of known attacks in it. Then it runs the real engine end to end, including
SQLite persistence, and reports wall time per stage and the findings produced.

Two questions, not one: how fast, and whether the detections still make sense
when the background is realistic rather than a hand-made scenario.

All data is synthetic and generated here from a fixed seed.

Usage:  python scripts/benchmark.py [--events 100000] [--seed 7]
"""

from __future__ import annotations

import argparse
import json
import random
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
DAY_SECONDS = 86_400
RETRY_SUCCESS_RATE = 0.9


def _stamp(seconds: float) -> str:
    return (START + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def generate(total: int, seed: int) -> tuple[list[dict[str, Any]], list[str]]:
    """Background traffic plus injected attacks. Returns events and attack labels."""
    rng = random.Random(seed)
    users = [f"user{i:04d}" for i in range(800)]
    assets = [f"SRV-{i:03d}" for i in range(60)]
    # Each user has a small set of machines they normally use.
    habits = {u: rng.sample(assets, rng.randint(1, 4)) for u in users}

    events: list[dict[str, Any]] = []
    counter = 0
    #: Attack events are prefixed "A", background "B", so every finding can be
    #: scored as a true or a false alarm without hand labelling.
    prefix = "A"

    def add(seconds: float, source: str, asset: str, kind: str, severity: int, actor: str) -> None:
        nonlocal counter
        counter += 1
        events.append(
            {
                "event_id": f"{prefix}{counter:07d}",
                "timestamp": _stamp(seconds),
                "source": source,
                "asset_id": asset,
                "event_type": kind,
                "severity": severity,
                "actor": actor,
            }
        )

    attacks: list[str] = []

    # --- injected attacks (kept small; the background is the point)
    base = 20_000
    for i in range(14):  # brute force: 14 failures in ~2 minutes
        add(base + i * 9, "auth", "SRV-007", "login_failed", 2, "svc_backup")
    attacks.append("P-1 brute force svc_backup@SRV-007")

    base = 40_000
    for i in range(5):  # compromise chain
        add(base + i * 15, "auth", "SRV-021", "login_failed", 2, "jdoe")
    add(base + 90, "auth", "SRV-021", "login_success", 1, "jdoe")
    add(base + 140, "file", "SRV-021", "file_changed", 3, "jdoe")
    add(base + 170, "file", "SRV-021", "privilege_change", 4, "jdoe")
    add(base + 200, "file", "SRV-021", "file_changed", 3, "jdoe")
    attacks.append("P-4 compromise chain jdoe@SRV-021")

    base = 60_000
    for i in range(9):  # spraying one asset
        add(base + i * 25, "auth", "SRV-033", "login_failed", 2, f"spray{i:02d}")
    attacks.append("P-3 spraying SRV-033")

    base = 70_000
    for i, asset in enumerate(["SRV-040", "SRV-041", "SRV-042", "SRV-043"]):
        add(base + i * 60, "auth", asset, "login_success", 1, "intruder")
    attacks.append("P-2 lateral movement intruder")

    # --- background: a working day, heavier in office hours
    prefix = "B"
    while len(events) < total:
        user = rng.choice(users)
        hour = rng.choices(range(24), weights=[1] * 7 + [6] * 11 + [2] * 6)[0]
        seconds = hour * 3600 + rng.random() * 3600
        asset = rng.choice(habits[user])
        roll = rng.random()
        if roll < 0.62:
            add(seconds, "auth", asset, "login_success", 1, user)
        elif roll < 0.70:
            add(seconds, "auth", asset, "login_failed", 1, user)
            # People who mistype their own password retry within seconds and
            # get in. The first version of this generator drew failures as
            # independent events, which no real user produces; one in ten is
            # still left unrecovered (gave up, locked out, wrong machine).
            if rng.random() < RETRY_SUCCESS_RATE:
                add(seconds + rng.uniform(4, 45), "auth", asset, "login_success", 1, user)
        elif roll < 0.95:
            add(seconds, "file", asset, "file_changed", rng.choice((0, 1, 1, 2)), user)
        else:
            add(seconds, "app", asset, "error", rng.choice((1, 2)), user)

    return events[:total], attacks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as workdir:
        work = Path(workdir)
        started = time.perf_counter()
        events, attacks = generate(args.events, args.seed)
        source_path = work / "events.json"
        source_path.write_text(json.dumps(events), encoding="utf-8")
        generated = time.perf_counter() - started

        repository = SqliteAnalysisRepository(work / "bench.db")
        repository.initialise()

        started = time.perf_counter()
        result = AnalysisEngine(repository).run(source_for("json", source_path), settings)
        elapsed = time.perf_counter() - started

        size = source_path.stat().st_size

    by_rule = Counter(f.rule_id for f in result.findings)
    levels = Counter(f.risk.level.value for f in result.findings if f.risk)

    def is_attack(finding: Any) -> bool:
        hits = sum(1 for eid in finding.evidence if eid.startswith("A"))
        return hits * 2 > len(finding.evidence)

    true_alarms = [f for f in result.findings if is_attack(f)]
    false_alarms = [f for f in result.findings if not is_attack(f)]
    false_by_rule = Counter(f.rule_id for f in false_alarms)
    summary = {
        "events": args.events,
        "seed": args.seed,
        "input_megabytes": round(size / 1_048_576, 1),
        "generation_seconds": round(generated, 2),
        "analysis_seconds": round(elapsed, 2),
        "events_per_second": round(args.events / elapsed),
        "nfr3_limit_seconds": 60,
        "nfr3_met": elapsed < 60,
        "valid": result.ingest.valid_count,
        "incidents": len(result.incidents),
        "largest_incident_events": max((len(i.event_ids) for i in result.incidents), default=0),
        "findings": len(result.findings),
        "findings_by_rule": dict(sorted(by_rule.items())),
        "findings_by_level": dict(sorted(levels.items())),
        "true_alarms": len(true_alarms),
        "true_alarm_rules": sorted({f.rule_id for f in true_alarms}),
        "false_alarms": len(false_alarms),
        "false_alarms_by_rule": dict(sorted(false_by_rule.items())),
        "false_alarms_per_10k_events": round(len(false_alarms) / args.events * 10_000, 2),
        "precision": round(len(true_alarms) / len(result.findings), 3) if result.findings else 1.0,
        # Ranking matters as much as detection: an analyst works top-down.
        "false_alarms_above_lowest_attack": sum(
            1
            for f in false_alarms
            if true_alarms
            and f.risk is not None
            and f.risk.score > min(t.risk.score for t in true_alarms if t.risk is not None)
        ),
        "injected_attacks": attacks,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.json_out:
        args.json_out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
