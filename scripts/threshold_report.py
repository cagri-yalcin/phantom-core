"""Measure what each detection threshold does, and write docs/THRESHOLDS.md (EK-19).

Two measurements per value: F1 on the labelled scenario library, and false
alarms plus detected attacks in 60,000 events of generated office traffic
(two seeds). One setting is varied at a time.

    python scripts/threshold_report.py            # about two minutes
"""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from generate_benchmark_data import generate  # noqa: E402

from phantom_core.config import apply_overrides, load_config  # noqa: E402
from phantom_core.core.engine import AnalysisEngine  # noqa: E402
from phantom_core.ingest.collector import DataCollector  # noqa: E402
from phantom_core.ingest.readers import source_for  # noqa: E402
from phantom_core.persist.sqlite import SqliteAnalysisRepository  # noqa: E402
from tests.quality.harness import load_scenarios, measure_all  # noqa: E402

OUT = ROOT / "docs" / "THRESHOLDS.md"
EVENTS, SEEDS = 30_000, (7, 11)

#: What the setting means, and why the shipped value is where it is.
SETTINGS: dict[str, tuple[list[float], str]] = {
    "failed_login_threshold": (
        [2, 3, 4, 5, 6, 8],
        "How many failed logins of one person on one asset make a P-1. **3 is not our choice, it "
        "is the value of the contract.** The measurement says that 4 is a little less noisy; the "
        "acceptance criterion asks for 3, so 3 it stays.",
    ),
    "window_seconds": (
        [60, 120, 200, 300, 450, 600, 900],
        "The window in which events are counted together; also the value of the contract.",
    ),
    "spray_distinct_actors": (
        [3, 4, 5, 6, 8, 10],
        "How many different accounts have to fail on one asset for password spraying (P-3).",
    ),
    "spray_fleet_distinct_actors": (
        [4, 5, 6, 7, 8, 9, 10, 12],
        "Number of accounts for a spray over several assets (P-7). The scenarios are clean at 4 "
        "too; the difference shows at scale: below 8 there are more false alarms.",
    ),
    "spray_fleet_distinct_assets": ([2, 3, 4], "The fewest assets P-7 has to extend over."),
    "spray_benign_success_ratio": (
        [0.1, 0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
        "If this share of the failing accounts gets in afterwards, it counts as a shared "
        "terminal and not as a spray.",
    ),
    "lateral_distinct_assets": (
        [2, 3, 4, 5],
        "How many new machines make lateral movement (P-2). On our data 2 stays clean as well; "
        "3 does not rest on the measurement but on two machines being ordinary use.",
    ),
    "lateral_window_seconds": ([120, 300, 600, 900, 1800], "The window P-2 looks at."),
    "lateral_rare_max_accesses": (
        [1, 2, 3, 4, 5],
        "Up to how many accesses a machine counts as unusual for this person.",
    ),
    "sustained_window_seconds": (
        [1800, 3600, 5400, 7200, 10800, 14400],
        "The long window for slow password guessing (P-6).",
    ),
    "sustained_threshold": (
        [8, 10, 12, 15, 18, 20, 25],
        "How many failed logins in the long window make a P-6 (one machine) or P-8 (many).",
    ),
    "slow_spray_distinct_actors": (
        [5, 7, 8, 10, 12, 14, 16, 20],
        "How many accounts that fail on one machine in the long window, "
        "and do not get in, make a P-9.",
    ),
}


def main() -> None:
    logging.disable(logging.CRITICAL)
    settings = load_config(ROOT / "config" / "default.yaml")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        streams = []
        for seed in SEEDS:
            path = work / f"{seed}.json"
            path.write_text(json.dumps(generate(EVENTS, seed)[0]), encoding="utf-8")
            streams.append(DataCollector().collect(source_for("json", path)))
        engine = AnalysisEngine(SqliteAnalysisRepository(work / "unused.db"))

        def at_scale(config: dict[str, Any]) -> tuple[int, int]:
            rules, false_alarms = set(), 0
            for index, stream in enumerate(streams):
                for f in engine.evaluate(stream, config).findings:
                    if sum(e.startswith("A") for e in f.evidence) * 2 > len(f.evidence):
                        rules.add((index, f.rule_id))
                    else:
                        false_alarms += 1
            return len(rules), false_alarms

        found_now, _ = at_scale(settings)
        parts, overview = [], []
        for name, (values, meaning) in SETTINGS.items():
            current = settings["correlation"][name]
            assert current in values, name
            rows, scores = [], []
            for value in values:
                config = apply_overrides(settings, {f"correlation.{name}": value})
                with tempfile.TemporaryDirectory(dir=work) as scenario_dir:
                    m, _ = measure_all(config, Path(scenario_dir), store=False)
                scores.append(m.f1)
                rules, false_alarms = at_scale(config)
                mark = f"**{value:g}** ←" if value == current else f"{value:g}"
                missed = "none" if rules >= found_now else f"{found_now - rules} missing"
                rows.append(
                    f"| {mark} | {m.f1:.3f} | {m.false_positives} | {m.false_negatives} "
                    f"| {false_alarms} | {missed} |"
                )
            print(name, flush=True)
            low = high = at = values.index(current)
            while low > 0 and scores[low - 1] == scores[at]:
                low -= 1
            while high + 1 < len(values) and scores[high + 1] == scores[at]:
                high += 1
            edge = []
            if low == at and at > 0:
                edge.append("the next lower value is worse")
            if high == at and at + 1 < len(values):
                edge.append("the next higher value is worse")
            overview.append(
                f"| `{name}` | {current:g} | {values[low]:g} – {values[high]:g} "
                f"| {', '.join(edge) or 'in the middle'} |"
            )
            parts.append(
                f"## `correlation.{name}`\n\n{meaning}\n\n"
                "| Value | F1 | False alarms, scenarios | Missed, scenarios "
                "| False alarms, 60k events | Missed, 60k events |\n"
                "|---|---|---|---|---|---|\n" + "\n".join(rows)
            )
    head = f"""# Why do the thresholds have these values?

*Written by `python scripts/threshold_report.py`; not edited by hand.*

In each table one setting changes and the others keep their default. The bold line with the
arrow is the current value. There are two separate measurements:

- **F1:** {len(load_scenarios())} labelled scenarios. The same side wrote the scenarios and
  the rules, so this column does not measure success in the real world, only whether a
  threshold stands at a cliff.
- **60 thousand events:** attacks hidden in ordinary office traffic
  ({len(SEEDS)} seeds × {EVENTS // 1000} thousand events).

To ask the same question about your own data, without labels:
`phantom-core sensitivity your-file.json`
"""
    head += (
        "\n## Summary\n\nThe unbroken range of tried values with the same F1 as today:\n\n"
        "| Setting | Today | Same F1 | Place of the current value |\n|---|---|---|---|\n"
        + "\n".join(overview) + "\n"
    )
    OUT.write_text(head + "\n" + "\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"written: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
