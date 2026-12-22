"""Build data/samples/demo.json from the labelled scenario library.

The contract sample has seven rows and one finding, which is right for an
acceptance test and thin for a demonstration. This merges the scenarios into one
synthetic event stream, then adds one duplicate and one invalid record so the
panel shows the rejection path as well as detections.

All events are synthetic and generated in this repository.

Usage:  python scripts/build_demo_dataset.py
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "tests" / "scenarios"
OUTPUT = ROOT / "data" / "samples" / "demo.json"

#: Every scenario starts at the same base time. Merged as-is, their failed
#: logins overlap and the correlator, correctly, reads 30 actors failing across
#: 11 assets as one fleet-wide spray - a detection the merge invented. Spacing
#: scenarios further apart than any correlation window keeps each one separate.
SCENARIO_SPACING = timedelta(hours=3)


def main() -> None:
    events: list[dict[str, object]] = []
    # Left out: threshold_* scenarios pin one setting (docs/THRESHOLDS.md), and what came after
    # v0.13.0 would shift every date and figure that the documentation shows of this file.
    later = ("threshold_", "distributed_guessing", "slow_spraying", "benign_monday")
    paths = [p for p in sorted(SCENARIOS.glob("*.json")) if not p.name.startswith(later)]
    for index, path in enumerate(paths):
        shift = SCENARIO_SPACING * index
        for event in json.loads(path.read_text(encoding="utf-8"))["events"]:
            moved = dict(event)
            stamp = datetime.fromisoformat(str(event["timestamp"]).replace("Z", "+00:00"))
            moved["timestamp"] = (stamp + shift).isoformat().replace("+00:00", "Z")
            events.append(moved)

    events.sort(key=lambda e: (str(e["timestamp"]), str(e["event_id"])))
    ids = [str(e["event_id"]) for e in events]
    if len(ids) != len(set(ids)):
        raise SystemExit("scenario event ids collide; demo dataset would be ambiguous")

    # One exact duplicate and one record that breaks two contract rules at once.
    events.append(dict(events[0]))
    events.append(
        {
            "event_id": "DEMO-BAD-01",
            "timestamp": "not-a-timestamp",
            "source": "app",
            "asset_id": "LAB-99",
            "event_type": "error",
            "severity": 9,
            "actor": "svc",
        }
    )

    OUTPUT.write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(events)} records "
          f"({len(events) - 2} unique valid, 1 duplicate, 1 invalid)")


if __name__ == "__main__":
    main()
