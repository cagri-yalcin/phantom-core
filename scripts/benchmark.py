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
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

import yaml
from generate_benchmark_data import RETRY_SUCCESS_RATE, generate

from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.report.hints import hints_for

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--retry-rate", type=float, default=RETRY_SUCCESS_RATE)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as workdir:
        work = Path(workdir)
        started = time.perf_counter()
        events, attacks = generate(args.events, args.seed, args.retry_rate)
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
    hints = hints_for(result.findings)
    unhinted = [f for f in result.findings if f.finding_id not in hints]
    false_by_rule = Counter(f.rule_id for f in false_alarms)
    summary = {
        "events": args.events,
        "seed": args.seed,
        "retry_rate": args.retry_rate,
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
        # The same count once findings marked "maybe a typing mistake" (ADR-17)
        # are set aside. An attack among the marked ones would be a real loss.
        "hinted": len(hints),
        "hinted_attacks": sum(1 for f in true_alarms if f.finding_id in hints),
        "precision_without_hinted": round(
            sum(1 for f in unhinted if is_attack(f)) / len(unhinted), 3
        )
        if unhinted
        else 1.0,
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
