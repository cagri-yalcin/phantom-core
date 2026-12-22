"""Shareable benchmark data for any Challenge 002 platform.

Writes a deterministic synthetic day of security events in the shared data
contract (CSV and JSON), plus a labels file naming the attacks buried in it.
Standard library only: copy this one file into any project and run it.

    python generate_benchmark_data.py --events 100000 --seed 7 --out bench/

Produces:
    bench/events.csv     the contract's seven columns
    bench/events.json    the same events as a JSON array
    bench/labels.json    which event ids belong to which injected attack

How to use the labels: every attack event id starts with "A", every background
event id with "B". A finding whose evidence is mostly "A" ids is a true alarm;
one whose evidence is mostly "B" ids is a false alarm on ordinary traffic. That
is the number a small hand-made sample cannot give you.

Background traffic models a working day: 800 users, 60 servers, each user with
1-4 habitual machines, office-hour peaks, and people who mistype a password and
succeed seconds later (90% of failures). The last point matters: without it,
every spraying rule fires on ordinary typos. All data is synthetic; IP-free by
design, since the contract has no IP field.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

START = datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
RETRY_SUCCESS_RATE = 0.9

FIELDS = ("event_id", "timestamp", "source", "asset_id", "event_type", "severity", "actor")

def _stamp(seconds: float) -> str:
    return (START + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def generate(
    total: int, seed: int, retry_success_rate: float = RETRY_SUCCESS_RATE
) -> tuple[list[dict[str, Any]], list[str]]:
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
            if rng.random() < retry_success_rate:
                add(seconds + rng.uniform(4, 45), "auth", asset, "login_success", 1, user)
        elif roll < 0.95:
            add(seconds, "file", asset, "file_changed", rng.choice((0, 1, 1, 2)), user)
        else:
            add(seconds, "app", asset, "error", rng.choice((1, 2)), user)

    return events[:total], attacks



def export(events: list[dict[str, Any]], attacks: list[str], out: Path, seed: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with (out / "events.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(events)
    (out / "events.json").write_text(json.dumps(events), encoding="utf-8")
    attack_ids = sorted(e["event_id"] for e in events if str(e["event_id"]).startswith("A"))
    (out / "labels.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "events": len(events),
                "attack_event_ids": attack_ids,
                "attacks": attacks,
                "rule": "evidence mostly 'A' ids = true alarm; mostly 'B' ids = false alarm",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--retry-rate",
        type=float,
        default=RETRY_SUCCESS_RATE,
        help="share of ordinary failed logins followed by a successful one",
    )
    parser.add_argument("--out", type=Path, default=Path("bench"))
    args = parser.parse_args()
    events, attacks = generate(args.events, args.seed, args.retry_rate)
    export(events, attacks, args.out, args.seed)
    print(f"{len(events)} events -> {args.out}/events.csv, events.json, labels.json")
    for attack in attacks:
        print(f"  injected: {attack}")


if __name__ == "__main__":
    main()
