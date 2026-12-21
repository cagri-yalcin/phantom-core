# ROADMAP — Phantom Core

**Takvim:** 21 Aralık 2026, 00:00 → 4 Ocak 2027, 00:00 (TR saati, UTC+3)
**Son geliştirme günü:** 3 Ocak 2027
**Durum anahtarı:** ⬜ başlamadı · 🟦 devam ediyor · ✅ bitti · ⚠️ eksik/bilinen sorun

---

## Faz 01 — Gereksinimler ve plan (Gün 1-2 · 21-22 Aralık)

| Çıktı | Durum |
|---|---|
| REQUIREMENTS.md — kullanıcı senaryoları, FR/NFR, kabul ölçütleri, kapsam dışı | ✅ |
| ROADMAP.md — fazlar, hedefler, durum | ✅ |
| AI_GUIDELINES.md — AI kuralları, proje bağlamı, kısıtlar | ✅ |
| Repo iskeleti, lisans, .gitignore, paket yapılandırması | ✅ |
| Veri sözleşmesi örnek dosyaları (CSV + JSON) | ✅ |
| Açık soruların kayda geçmesi (Q-1 … Q-5) | ✅ |

**Faz çıkış ölçütü:** Her fonksiyonel gereksinimin bir kabul ölçütü var ve kapsam
dışı başlığı yazılı. → **Karşılandı.**

---

## Faz 02 — Mimari ve veri modeli (Gün 3-4 · 23-24 Aralık)

| Çıktı | Durum |
|---|---|
| ARCHITECTURE.md — bileşen diyagramı, veri akışı | ✅ |
| Veritabanı şeması (events, findings, incidents, runs, contributions, baselines) | ✅ |
| Port/arayüz tanımları (domain tipleri, protokoller) | ✅ |
| API taslağı (uçlar, istek/yanıt şemaları, hata kodları) | ✅ |
| **İki mimari alternatif** ve gerekçeli karar (ADR-1) | ✅ |
| Eklenti arayüzü sözleşmesi | ✅ |
| Varsayılan yapılandırma (`config/default.yaml`) | ✅ |
| Risk ölçeği doğrulama betiği (`scripts/risk_scale_check.py`) | ✅ |

**Faz çıkış ölçütü:** Bir modülün sorumluluğu diyagramda ve kodda aynı yerde
izlenebiliyor; her mimari karar yazılı gerekçeye sahip. → **Karşılandı.**

**Not:** Faz 02, planlanan 23-24 Aralık yerine 21 Aralık'ta tamamlandı. Kazanılan
süre EK-1 … EK-6 özgün katkılarına ve Faz 05'in yılbaşına denk gelen kısmına
aktarıldı. Faz 02'de bir doküman iddiası çalıştırılarak yanlışlandı ve düzeltildi
(bkz. AI_USAGE_LOG AIL-005).

---

## Faz 03 — Çekirdek ve modüller (Gün 5-8 · 25-28 Aralık)

| Çıktı | Durum |
|---|---|
| Domain tipleri (Event, Finding, Incident, RiskScore, Run, Contribution) | ⬜ |
| Ingest: CSV/JSON okuyucu, şema doğrulama, normalleştirme, tekilleştirme | ⬜ |
| Plugin Manager + ortak arayüz | ⬜ |
| Eklenti 1: eşik tabanlı başarısız giriş tespiti (asgari sözleşme kuralı) | ⬜ |
| Eklenti 2: dosya bütünlüğü / erişim sonrası etkinlik | ⬜ |
| Correlation Engine: olay grafiği, bağlı bileşenler, zincir örüntüleri | ⬜ |
| Risk Engine: katkı bazlı puanlama, doygunluk fonksiyonu, gerekçe üretimi | ⬜ |
| Persist: SQLite repository, şema göçü, idempotent yazım | ⬜ |
| Merkezi loglama altyapısı | ⬜ |
| Birim testleri (ingest, risk, korelasyon) | ⬜ |

**Faz çıkış ölçütü:** CLI ile 7 satırlık örnek uçtan uca işlenebiliyor; AC-1 … AC-4 geçiyor.

---

## Faz 04 — Entegrasyon (Gün 9-10 · 29-30 Aralık)

| Çıktı | Durum |
|---|---|
| REST API uçları (başlatma, durum, bulgular, rapor, sağlık) | ⬜ |
| Asenkron iş kuyruğu; kalıcı iş durumu | ⬜ |
| Reporting Engine: JSON + CSV | ⬜ |
| Çalıştırma parmak izi ve `runs diff` komutu | ⬜ |
| Dockerfile + docker-compose + çalıştırma talimatı | ⬜ |
| Entegrasyon testleri (API + veritabanı) | ⬜ |

**Faz çıkış ölçütü:** Uçtan uca çalışan ilk sürüm; `docker compose up` ile ayağa
kalkıyor ve AC-5, AC-6 geçiyor.

---

## Faz 05 — Kalite ve güvenlik (Gün 11-12 · 31 Aralık - 1 Ocak)

| Çıktı | Durum |
|---|---|
| E2E kabul testleri (AC-1 … AC-6) | ⬜ |
| Sınır durum testleri: boş dosya, bozuk JSON, dev dosya, eklenti çökmesi | ⬜ |
| Tespit kalitesi ölçüm düzeneği (precision / recall / F1) | ⬜ |
| GitHub Actions CI: Linux + Windows, Python 3.10-3.13 | ⬜ |
| Kapsam eşiği (%85) ve F1 eşiği (0.85) CI'da zorlanır | ⬜ |
| SECURITY.md — kapsam, girdi güvenliği, sınırlamalar | ⬜ |
| Eklenti uyum test takımı | ⬜ |
| `mypy --strict` ve linter temiz | ⬜ |
| Refactoring + regresyon testleri | ⬜ |

**Faz çıkış ölçütü:** CI yeşil, gerçek test çıktısı TEST_REPORT.md'de, bilinen
eksikler yazılı.

---

## Faz 06 — Teslim (Gün 13-14 · 2-3 Ocak)

| Çıktı | Durum |
|---|---|
| README.md — kurulum, çalıştırma, API, örnek kullanım | ⬜ |
| TEST_REPORT.md — komutlar, ortam, gerçek sonuçlar, istisnalar | ⬜ |
| AI_USAGE_LOG.md — promptlar, kararlar, reddedilen öneriler, doğrulama | ⬜ |
| CHANGELOG.md güncel | ⬜ |
| 2-3 sayfalık teknik PDF rapor | ⬜ |
| 3-5 dakikalık demo kaydı | ⬜ |
| `v1.0.0` sürüm etiketi | ⬜ |
| Sıfırdan kurulum doğrulaması (temiz ortam) | ⬜ |

**Faz çıkış ölçütü:** Repo linki, sürüm etiketi, PDF ve demo hazır; kurulum
komutları temiz bir makinede çalışıyor.

---

## Özgün katkılar (rehberin asgarisinin üstü)

Rehber bunları istemiyor; puan tablosundaki **Algoritma geliştirme (20)**,
**Özgünlük (10)**, **Teknik derinleşme (10)**, **Ürünleşme (10)** ve
**Gelişime açıklık (10)** kalemleri için ekleniyor.

| # | Katkı | Neden | Faz |
|---|---|---|---|
| EK-1 | Olay grafiği üzerinden çok aşamalı korelasyon | Tek boyutlu gruplama yatay hareketi ve püskürtmeyi göremez | 03 |
| EK-2 | Katkı bazlı açıklanabilir risk + doygunluk sınırlaması | Klipleme sıralamayı yok eder; gerekçesiz puan karar desteği değildir | 03 |
| EK-3 | Çalıştırma parmak izi ve `runs diff` | "Tekrarlanabilir" iddiasını kanıta çevirir; farkın kaynağını söyler | 04 |
| EK-4 | Tespit kalitesi ölçüm düzeneği (F1 eşiği CI'da) | Testin geçmesi yetmez; tespitin ne kadar iyi olduğu ölçülmeli | 05 |
| EK-5 | Eklenti SDK'sı + uyum test takımı | "Çekirdeği değiştirmeden eklenti eklenir" iddiasını testle kanıtlar | 05 |
| EK-6 | Ham log adaptörü (AIT uyumlu) | Sözleşme dışı kaynağı çekirdeği değiştirmeden sözleşmeye çevirir | 05-06 |

---

## Bilinen eksikler ve riskler

| Risk | Etki | Azaltma |
|---|---|---|
| Ortak değerlendirme paketi henüz gelmedi | Kabul testleri kesinleşmedi | Sözleşmeye göre yazıldı; paket gelince sürüm sabitlenir |
| AIT veri seti 3.4 GB ve CC BY-NC-SA | Repoya konamaz, CI'da indirilemez | Veri repo dışı; indirme betiği + atıf; CI küçük sentetik örnekle çalışır |
| 14 günün 4'ü yılbaşına denk geliyor | Faz 05 sıkışabilir | Faz 05 işlerinin bir kısmı Faz 03-04 içinde öne çekildi |
| Kapsam şişmesi (bonus özellikler) | Zorunlu işlevler zayıf kalabilir | Bonuslar yalnızca ilgili faz çıkış ölçütü karşılandıktan sonra |

---

## Sürüm planı

| Sürüm | İçerik | Hedef |
|---|---|---|
| v0.1.0 | Faz 01-02 çıktıları: dokümanlar, iskelet, şema | 24 Aralık |
| v0.2.0 | Faz 03: çekirdek, eklentiler, korelasyon, risk, veritabanı | 28 Aralık |
| v0.3.0 | Faz 04: API, asenkron, rapor, Docker, parmak izi | 30 Aralık |
| v0.4.0 | Faz 05: testler, CI, ölçüm düzeneği, güvenlik | 1 Ocak |
| v1.0.0 | Teslim: dokümanlar, PDF rapor, demo | 3 Ocak |
