"""Risk olcegi dogrulama betigi.

ARCHITECTURE.md bolum 7'deki katki formullerini ve doygunluk fonksiyonunu
bagimsiz olarak hesaplar. Amac: dokumandaki sayilari iddia olmaktan cikarip
calistirilabilir kanita cevirmek.

Kullanim:  python scripts/risk_scale_check.py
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
    """ARCHITECTURE 7.1'deki yedi katkiyi hesaplar. Isaretler korunur."""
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
    """0-100 araligina doygunlukla sikistirir. Monoton artan."""
    return 100.0 * (1.0 - math.exp(-max(0.0, raw) / tau))


def main() -> None:
    print("== AC-3 senaryosu (rehberin E01-E03 ornegi) ==")
    # Yas: en yeni kanit E03 10:02, referans zaman 11:00 -> 58 dakika.
    c = contributions(
        n=3, threshold=3, severity_max=2, span_minutes=2,
        criticality=0.8, stages=2, z=None, age_hours=58 / 60,
    )
    for name, value in c.items():
        print(f"  {name:20s} {value:+7.2f}")
    raw = sum(c.values())
    print(f"  {'TOPLAM (S)':20s} {raw:+7.2f}")
    print(f"  puan = {saturate(raw):.2f}  (tau={TAU})")

    print("\n== Olcek davranisi ==")
    for s in (10, 20, 40, 60, 72, 80, 90, 100):
        print(f"  S={s:4d} -> {saturate(s):6.2f}")

    print("\n== Monotonluk ve sinir ==")
    previous = -1.0
    monotonic = True
    for step in range(0, 20_001):
        value = saturate(step / 10)
        if value < previous or not (0.0 <= value <= 100.0):
            monotonic = False
            break
        previous = value
    print(f"  0 <= S <= 2000 araliginda monoton artan ve sinirli: {monotonic}")

    print("\n== float64 doygunluk siniri ==")
    s = 1.0
    while saturate(s) < 100.0 and s < 1e6:
        s += 1.0
    print(f"  puan float64'te ilk kez 100.0'a esitleniyor: S = {s:.0f}")
    budget = sum(v for k, v in WEIGHTS.items() if k != "recency_decay")
    print(f"  mevcut kural setinin pozitif katki butcesi: S_max = {budget:.0f}")
    print(f"  S_max puani = {saturate(budget):.2f}  -> tavan bastirilmiyor")

    print("\n== Klipleme ile karsilastirma ==")
    print(f"  {'S':>5} {'min(S,100)':>12} {'doygunluk':>12}")
    for s_val in (50, 100, 200, 500):
        print(f"  {s_val:5d} {min(s_val, 100):12.2f} {saturate(s_val):12.2f}")
    print("  -> klipleme S=100 ve S=500'u ayni puana oturtur; doygunluk ayirir.")


if __name__ == "__main__":
    main()
