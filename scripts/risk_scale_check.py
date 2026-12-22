"""Checks the risk scale without the engine.

Recomputes the contribution formulas and the saturation function of
ARCHITECTURE.md section 7 on its own, so that the numbers in that document are
something to run instead of something to believe.

Usage:  python scripts/risk_scale_check.py
"""

from __future__ import annotations

import math

WEIGHTS = {
    "severity_base": 25.0,
    "rule_prior": 25.0,
    "volume": 20.0,
    "velocity": 15.0,
    "asset_criticality": 10.0,
    "chain_depth": 20.0,
    "baseline_deviation": 10.0,
    "recency_decay": 10.0,
}
VOLUME_REFERENCE = 10
RATE_REFERENCE_PER_MIN = 10.0
RECENCY_HALF_LIFE_HOURS = 72
MAX_STAGES = 3
TAU = 45.0


def contributions(
    *,
    n: int,
    threshold: int,
    severity_max: int,
    span_minutes: float,
    criticality: float,
    stages: int,
    z: float | None,
    age_hours: float,
) -> dict[str, float]:
    """The contributions of ARCHITECTURE 7.1, signs included."""
    rate = n / max(span_minutes, 1.0)
    return {
        "severity_base": WEIGHTS["severity_base"] * severity_max / 4,
        "rule_prior": 0.0,  # P-1, the contract rule, carries no prior
        "volume": WEIGHTS["volume"]
        * min(1.0, math.log(1 + n / threshold) / math.log(1 + VOLUME_REFERENCE)),
        "velocity": WEIGHTS["velocity"] * min(1.0, rate / RATE_REFERENCE_PER_MIN),
        "asset_criticality": WEIGHTS["asset_criticality"] * (criticality - 0.5) * 2,
        "chain_depth": WEIGHTS["chain_depth"] * (stages - 1) / (MAX_STAGES - 1),
        "baseline_deviation": (
            0.0 if z is None else WEIGHTS["baseline_deviation"] * math.tanh(z / 3)
        ),
        "recency_decay": -WEIGHTS["recency_decay"]
        * (1 - math.exp(-age_hours / RECENCY_HALF_LIFE_HOURS)),
    }


def saturate(raw: float, tau: float = TAU) -> float:
    """Squeezes a sum into 0-100 by saturation; always increasing."""
    return 100.0 * (1.0 - math.exp(-max(0.0, raw) / tau))


def main() -> None:
    print("== The AC-3 scenario (E01-E03 of the challenge guide) ==")
    # Age: newest evidence E03 at 10:02, reference time 11:00 -> 58 minutes.
    c = contributions(
        n=3, threshold=3, severity_max=2, span_minutes=2,
        criticality=0.8, stages=2, z=None, age_hours=58 / 60,
    )
    for name, value in c.items():
        print(f"  {name:20s} {value:+7.2f}")
    raw = sum(c.values())
    print(f"  {'SUM (S)':20s} {raw:+7.2f}")
    print(f"  score = {saturate(raw):.2f}  (tau={TAU})")

    print("\n== How the scale behaves ==")
    for s in (10, 20, 40, 60, 72, 80, 90, 100):
        print(f"  S={s:4d} -> {saturate(s):6.2f}")

    print("\n== Monotonic and bounded ==")
    previous = -1.0
    monotonic = True
    for step in range(0, 20_001):
        value = saturate(step / 10)
        if value < previous or not (0.0 <= value <= 100.0):
            monotonic = False
            break
        previous = value
    print(f"  rising and bounded for 0 <= S <= 2000: {monotonic}")

    print("\n== Where float64 saturates ==")
    s = 1.0
    while saturate(s) < 100.0 and s < 1e6:
        s += 1.0
    print(f"  the score first equals 100.0 in float64 at S = {s:.0f}")
    budget = sum(v for k, v in WEIGHTS.items() if k != "recency_decay")
    print(f"  largest positive sum the contributions allow: S_max = {budget:.0f}")
    print(f"  score at S_max = {saturate(budget):.2f}  -> the ceiling is not reached")

    print("\n== Compared with clipping ==")
    print(f"  {'S':>5} {'min(S,100)':>12} {'saturation':>12}")
    for s_val in (50, 100, 200, 500):
        print(f"  {s_val:5d} {min(s_val, 100):12.2f} {saturate(s_val):12.2f}")
    print("  -> clipping gives S=100 and S=500 the same score; saturation tells them apart.")


if __name__ == "__main__":
    main()
