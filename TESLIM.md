# Teslim sayfası — Challenge 002 / Phantom Core

Rehberin istediği her madde ve kanıtının yeri. **İbrahim Çağrı Yalçın** · 21 Aralık 2026 – 3 Ocak 2027

| Teslim öğesi | Nerede | Durum |
|---|---|---|
| Repo | https://github.com/cagri-yalcin/phantom-core | ✅ |
| Sürüm etiketi | [Releases](https://github.com/cagri-yalcin/phantom-core/releases) | 🟦 ara sürümler yayında, `v1.0.0` teslimde |
| Teknik rapor (2-3 sayfa) | [docs/TEKNIK_RAPOR.pdf](docs/TEKNIK_RAPOR.pdf) | ✅ 3 sayfa, `v1.0.0`'da yenilenecek |
| Demo (3-5 dakika) | [docs/DEMO.mp4](docs/DEMO.mp4) | ✅ 4 dk 35 sn, sessiz ve altyazılı, v0.16.0 ile kaydedildi; `v1.0.0`'da yenilenecek |
| Sıfırdan kurulum | [README.md](README.md) | 🟦 v0.15.0 yeni klonda denendi, `v1.0.0`'da yinelenecek |

Beş dakikada denemek için:

```bash
git clone https://github.com/cagri-yalcin/phantom-core && cd phantom-core
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
phantom-core analyze data/samples/acceptance.csv  # rehberin 7 satırlık örneği
pytest
```

## Ortak asgari doğrulamalar

| Senaryo | Test (`tests/e2e/test_acceptance.py`) |
|---|---|
| İçe aktarım: 5 geçerli, 1 tekrar, 1 geçersiz | `test_acceptance_ingest` |
| Korelasyon: 5 dakikada ≥3 `login_failed` | `test_acceptance_correlation` |
| Risk: açıklamalı, 0-100, tekrarlanabilir | `test_acceptance_risk` |
| Kanıt: E01-E03 korunur | `test_acceptance_evidence` |
| Raporlama: sayılar, bulgular, gerekçeler | `test_acceptance_report` |
| Yeniden çalıştırma: aynı sonuç, kayıt katlanmaz | `test_acceptance_rerun_idempotent` |

## Zorunlu alanlar

| Alan | Kod | Kanıt |
|---|---|---|
| Python / OOP | [domain](src/phantom_core/domain), [ports](src/phantom_core/ports) | [test_dependency_boundaries.py](tests/unit/test_dependency_boundaries.py), `mypy --strict` |
| REST API | [api](src/phantom_core/api) | [test_api.py](tests/integration/test_api.py) |
| Veritabanı | [persist](src/phantom_core/persist) | [test_repository.py](tests/integration/test_repository.py), [test_databases.py](tests/integration/test_databases.py) |
| Eklenti mimarisi | [plugins](src/phantom_core/plugins), 5 yerleşik eklenti | [test_plugin_contract.py](tests/unit/test_plugin_contract.py); CI ayrı bir paket kurar |
| JSON / CSV | [ingest](src/phantom_core/ingest) | [test_ingest.py](tests/unit/test_ingest.py) |
| Asenkron çalışma | [api](src/phantom_core/api) | [test_jobs.py](tests/integration/test_jobs.py) |
| Hata yönetimi / log | [observability](src/phantom_core/observability) | [TEST_REPORT.md](TEST_REPORT.md), sınır durumları tablosu |
| Pytest | [tests](tests) | birim, entegrasyon, uçtan uca, kalite |
| Docker / CI | [Dockerfile](Dockerfile), [tests.yml](.github/workflows/tests.yml) | [Actions](https://github.com/cagri-yalcin/phantom-core/actions): 9 iş |

Dokuz modülün kod karşılığı [ARCHITECTURE.md](ARCHITECTURE.md) bölüm 3.1'de.

## İsteğe bağlı özellikler

| Rehberin önerisi | Durum | Kanıt |
|---|---|---|
| Web arayüzü | ✅ | [test_panel.py](tests/integration/test_panel.py) |
| Görselleştirme | ✅ katkı çubukları, zaman çizelgesi | [panel.png](docs/assets/panel.png) |
| AI destekli açıklama | ✅ üç gerçek yerel modelle denendi | [test_explain.py](tests/unit/test_explain.py), [real-model.yml](.github/workflows/real-model.yml), [TEST_REPORT.md](TEST_REPORT.md) bölüm 9.5 |
| Rol tabanlı yetkilendirme | ✅ | [test_auth.py](tests/integration/test_auth.py) |
| Performans ölçümü | ✅ | [benchmark.py](scripts/benchmark.py), [TEST_REPORT.md](TEST_REPORT.md) bölüm 9 |
| PDF raporlama | ✅ | [test_report_pdf.py](tests/unit/test_report_pdf.py) |
| Geliştiriciye açık eklenti arayüzü | ✅ `plugins new`, `plugins check` | [test_plugin_tools.py](tests/unit/test_plugin_tools.py) |

Rehberde olmayan ekler (EK-1 … EK-24) [ROADMAP.md](ROADMAP.md)'de.

## Belgeler

[README](README.md) · [REQUIREMENTS](REQUIREMENTS.md) · [ARCHITECTURE](ARCHITECTURE.md) ·
[ROADMAP](ROADMAP.md) · [AI_GUIDELINES](AI_GUIDELINES.md) · [AI_USAGE_LOG](AI_USAGE_LOG.md) ·
[TEST_REPORT](TEST_REPORT.md) · [SECURITY](SECURITY.md) · [CHANGELOG](CHANGELOG.md)

## Açık kalanlar

- **Ortak değerlendirme paketi** bu repoda yok. Doğrulama rehberdeki 7 satırlık örnek ve
  kendi sentetik verimizle yapıldı; paket gelince aynı testlere eklenecek.
- Teknik sınırlar: [README.md](README.md), "Bilinen sınırlamalar".
