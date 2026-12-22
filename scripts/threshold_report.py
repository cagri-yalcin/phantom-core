"""Measure what each detection threshold does, and write docs/ESIKLER.md (EK-19).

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

OUT = ROOT / "docs" / "ESIKLER.md"
EVENTS, SEEDS = 30_000, (7, 11)

#: What the setting means, and why the shipped value is where it is.
SETTINGS: dict[str, tuple[list[float], str]] = {
    "failed_login_threshold": (
        [2, 3, 4, 5, 6, 8],
        "Aynı kişi + aynı varlıkta kaç başarısız giriş P-1 sayılır. **3 bizim seçimimiz değil, "
        "sözleşmenin değeri.** Ölçüm 4'ün gürültüde biraz daha iyi olduğunu söylüyor; "
        "kabul ölçütü 3 istediği için 3'te duruyoruz.",
    ),
    "window_seconds": (
        [60, 120, 200, 300, 450, 600, 900],
        "Olayların birlikte sayıldığı pencere; bu da sözleşmenin değeri.",
    ),
    "spray_distinct_actors": (
        [3, 4, 5, 6, 8, 10],
        "Bir varlıkta kaç farklı hesap başarısız olursa parola püskürtme (P-3) sayılır.",
    ),
    "spray_fleet_distinct_actors": (
        [4, 5, 6, 7, 8, 9, 10, 12],
        "Birden çok varlığa yayılmış püskürtme (P-7) için hesap sayısı. Senaryolar 4'te de "
        "temiz; fark ölçekte: 8'in altında yanlış alarm artıyor.",
    ),
    "spray_fleet_distinct_assets": ([2, 3, 4], "P-7'nin yayılması gereken en az varlık."),
    "spray_benign_success_ratio": (
        [0.1, 0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
        "Başarısız olan hesapların bu kadarı sonra girebildiyse ortak terminal sayılır, "
        "püskürtme değil.",
    ),
    "lateral_distinct_assets": (
        [2, 3, 4, 5],
        "Yanal hareket (P-2) için kaç yeni makine. Bizim verimizde 2 de temiz kalıyor; "
        "3'te durmamızın dayanağı ölçüm değil, iki makine kullanmanın olağan olması.",
    ),
    "lateral_window_seconds": ([120, 300, 600, 900, 1800], "P-2'nin baktığı pencere."),
    "lateral_rare_max_accesses": (
        [1, 2, 3, 4, 5],
        "Bir makine bu kişi için kaç erişime kadar 'alışılmadık' sayılır.",
    ),
    "sustained_window_seconds": (
        [1800, 3600, 5400, 7200, 10800, 14400],
        "Yavaş kaba kuvvetin (P-6) arandığı uzun pencere.",
    ),
    "sustained_threshold": (
        [8, 10, 12, 15, 18, 20, 25],
        "Uzun pencerede kaç başarısız giriş P-6 (tek makine) ya da P-8 (birçok makine) sayılır.",
    ),
    "slow_spray_distinct_actors": (
        [5, 7, 8, 10, 12, 14, 16, 20],
        "Bir makinede uzun pencerede yanılıp sonra da giremeyen kaç hesap P-9 sayılır.",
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
                missed = "—" if rules >= found_now else f"{found_now - rules} eksik"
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
                edge.append("bir küçüğü kötüleştiriyor")
            if high == at and at + 1 < len(values):
                edge.append("bir büyüğü kötüleştiriyor")
            overview.append(
                f"| `{name}` | {current:g} | {values[low]:g} – {values[high]:g} "
                f"| {', '.join(edge) or 'ortada'} |"
            )
            parts.append(
                f"## `correlation.{name}`\n\n{meaning}\n\n"
                "| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan "
                "| 60 bin olayda yanlış alarm | 60 bin olayda kaçan |\n"
                "|---|---|---|---|---|---|\n" + "\n".join(rows)
            )
    head = f"""# Eşikler neden bu değerlerde?

*Bu dosyayı `python scripts/threshold_report.py` yazar; elle düzenlenmez.*

Her tabloda tek bir ayar değişiyor, diğerleri varsayılanda kalıyor. Kalın ve oklu
satır bugünkü değer. İki ayrı ölçüm var:

- **F1:** {len(load_scenarios())} etiketli senaryo. Senaryoları da kuralları da aynı taraf yazdı; bu
  sütun gerçek dünyadaki başarı değil, "eşik uçurumun kenarında mı" ölçüsüdür.
- **60 bin olay:** sıradan ofis trafiği içine gömülü saldırılar
  ({len(SEEDS)} tohum × {EVENTS // 1000} bin olay).

Kendi verinizde aynı soruyu etiketsiz sormak için:
`phantom-core sensitivity dosyanız.json`
"""
    head += (
        "\n## Özet\n\nF1'in en iyi olduğu, denenen değerler arasındaki kesintisiz aralık:\n\n"
        "| Ayar | Bugün | Aynı F1 | Bugünkü değerin yeri |\n|---|---|---|---|\n"
        + "\n".join(overview) + "\n"
    )
    OUT.write_text(head + "\n" + "\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"written: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
