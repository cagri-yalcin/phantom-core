# ROADMAP — Phantom Core

**Takvim:** 21 Aralık 2026, 00:00 → 4 Ocak 2027, 00:00 (TR saati, UTC+3)
**Son geliştirme günü:** 3 Ocak 2027
**Durum anahtarı:** ⬜ başlamadı · 🟦 devam ediyor · ✅ bitti · ⚠️ eksik/bilinen sorun

**Gerçek takvim.** Faz başlıklarındaki gün aralıkları **plandır**. Faz 01-05 ve
v0.7.0'a kadarki her şey 21 Aralık'ta yapıldı; gerçek tarih commit geçmişinde.
Kalan süre ölçülmemiş maddelere ayrıldı (bkz. takvim notu).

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
| Domain tipleri (Event, Finding, Incident, RiskScore, Run, Contribution) | ✅ |
| Ingest: CSV/JSON okuyucu, şema doğrulama, normalleştirme, tekilleştirme | ✅ |
| Plugin Manager + ortak arayüz | ✅ |
| Eklenti 1 `failed_login_threshold` (P-1, asgari sözleşme kuralı) | ✅ |
| Eklenti 2 `post_access_activity` (P-5, erişim sonrası etkinlik) | ✅ |
| Eklenti 3 `sustained_pressure` (P-6, uzun pencereli süreklilik) | ✅ |
| Correlation Engine: olay grafiği, bağlı bileşenler, zincir örüntüleri (P-2, P-3, P-4, P-7) | ✅ |
| Risk Engine: katkı bazlı puanlama, doygunluk fonksiyonu, gerekçe üretimi | ✅ |
| Persist: SQLite repository, şema, idempotent yazım, Welford taban çizgisi | ✅ |
| Merkezi yapılandırılmış loglama | ✅ |
| CLI (`analyze`, `runs`, `diff`, `plugins`, `serve`) | ✅ |
| Birim testleri | ✅ 113 test |

**Faz çıkış ölçütü:** CLI ile 7 satırlık örnek uçtan uca işleniyor; AC-1 … AC-4
geçiyor. → **Karşılandı.**

---

## Faz 04 — Entegrasyon (Gün 9-10 · 29-30 Aralık)

| Çıktı | Durum |
|---|---|
| REST API uçları (başlatma, durum, bulgular, incident, rapor, runs, diff, plugins, health) | ✅ |
| Asenkron iş kuyruğu; veritabanında kalıcı iş durumu; orphan kurtarma | ✅ |
| Reporting Engine: JSON + CSV | ✅ |
| Çalıştırma parmak izi (5 bileşen) ve `runs diff` | ✅ |
| Dockerfile (çok aşamalı, root olmayan kullanıcı) + docker-compose | ✅ |
| Entegrasyon testleri (API + veritabanı + CLI) | ✅ 44 test |

**Faz çıkış ölçütü:** Uçtan uca çalışan ilk sürüm; AC-5 ve AC-6 geçiyor.
→ **Karşılandı.**

---

## Faz 05 — Kalite ve güvenlik (Gün 11-12 · 31 Aralık - 1 Ocak)

| Çıktı | Durum |
|---|---|
| E2E kabul testleri (AC-1 … AC-6) | ✅ 7 test |
| Sınır durum testleri (13 senaryo, bkz. TEST_REPORT bölüm 6) | ✅ |
| Tespit kalitesi ölçüm düzeneği (precision / recall / F1) | ✅ 11 senaryo (v0.14.0'dan beri 18) |
| GitHub Actions CI: Ubuntu + Windows, Python 3.10 ve 3.13, 4 iş | ✅ |
| Kapsam eşiği (%85) ve F1 eşiği (0.85) CI'da zorlanır | ✅ |
| SECURITY.md — kapsam, veri politikası, girdi güvenliği, sınırlamalar | ✅ |
| Eklenti uyum test takımı (EK-5) | ✅ 20 test |
| `mypy --strict` ve `ruff` temiz | ✅ |
| TEST_REPORT.md — gerçek çıktılar ve karşılanmayan maddeler | ✅ |

**Faz çıkış ölçütü:** 168 test geçiyor, kapsam %90, tespit F1 1.000, gerçek test
çıktısı TEST_REPORT.md'de, bilinen eksikler yazılı. → **Karşılandı.**

---

## Faz 06 — Teslim (Gün 13-14 · 2-3 Ocak)

| Çıktı | Durum |
|---|---|
| README.md — kurulum, çalıştırma, API, örnek kullanım | 🟦 her sürümde güncel, son okuma teslimde |
| TEST_REPORT.md — komutlar, ortam, gerçek sonuçlar, istisnalar | 🟦 |
| AI_USAGE_LOG.md — promptlar, kararlar, reddedilen öneriler, doğrulama | 🟦 |
| CHANGELOG.md güncel | 🟦 |
| 2-3 sayfalık teknik PDF rapor | 🟦 `docs/TEKNIK_RAPOR.pdf` var; v1.0.0'da yeniden üretilecek |
| 3-5 dakikalık demo kaydı | 🟦 `docs/DEMO.mp4`, 4 dk 35 sn, v0.16.0; v1.0.0'da yenilenecek |
| `v1.0.0` sürüm etiketi | ⬜ |
| Sıfırdan kurulum doğrulaması (temiz ortam) | 🟦 v0.15.0'da GitHub'dan yeni klon + yeni venv: 516 test geçti; v1.0.0'da yinelenecek |

**Faz çıkış ölçütü:** Repo linki, sürüm etiketi, PDF ve demo hazır; kurulum
komutları temiz bir makinede çalışıyor.

---

## Özgün katkılar (rehberin asgarisinin üstü)

Rehber bunları istemiyor; puan tablosundaki **Algoritma geliştirme (20)**,
**Özgünlük (10)**, **Teknik derinleşme (10)**, **Ürünleşme (10)** ve
**Gelişime açıklık (10)** kalemleri için ekleniyor.

| # | Katkı | Neden | Faz |
|---|---|---|---|
| EK-1 | Olay grafiği üzerinden çok aşamalı korelasyon | Tek boyutlu gruplama yatay hareketi ve püskürtmeyi göremez | 03 ✅ |
| EK-2 | Katkı bazlı açıklanabilir risk + doygunluk sınırlaması | Klipleme sıralamayı yok eder; gerekçesiz puan karar desteği değildir | 03 ✅ |
| EK-3 | Çalıştırma parmak izi ve `runs diff` | "Tekrarlanabilir" iddiasını kanıta çevirir; farkın kaynağını söyler | 04 ✅ |
| EK-4 | Tespit kalitesi ölçüm düzeneği (F1 eşiği CI'da) | Testin geçmesi yetmez; tespitin ne kadar iyi olduğu ölçülmeli | 05 ✅ |
| EK-5 | Eklenti SDK'sı + uyum test takımı | "Çekirdeği değiştirmeden eklenti eklenir" iddiasını testle kanıtlar | 05 ✅ |
| EK-6 | Ham log adaptörü (AIT uyumlu) | Sözleşme dışı kaynağı çekirdeği değiştirmeden sözleşmeye çevirir | 06 ✅ (sshd/sudo, ADR-12) |
| EK-7 | Ölçümün yakaladığı boşlukları kapatan P-6 / P-7 / bastırma sezgiseli | F1 0.824 → 1.000; kanıtlı iyileştirme | 05 ✅ |
| EK-8 | Web paneli: puan gerekçesinin görselleştirilmesi, çalıştırma karşılaştırma, kaynak izin listesi | Açıklanabilirliği görünür kılar; panel okuma yüzeyini genişlettiği için ADR-8 ile birlikte | 06 ✅ |
| EK-9 | Ölçekte benchmark (100k olay, doğru/yanlış alarm sayımı) ve bulduğu üç tasarım hatasının düzeltilmesi | NFR-3'ü ölçer; küçük senaryoların göremediği hataları bulur | 06 ✅ |
| EK-10 | Testlerin testi: Hypothesis özellik testleri, doküman = davranış testleri, bozma denemeleri | "Testler geçiyor" yerine "testler hatayı yakalıyor" kanıtı | 06 ✅ |
| EK-11 | Paylaşılabilir benchmark üreteci (tek dosya, yalnızca stdlib, etiketli) | Diğer katılımcılar aynı ölçütle kendini ölçebilir | 06 ✅ |
| EK-12 | Güvenlik sertleştirmesi: DNS rebinding'e karşı Host izin listesi, CSV formül enjeksiyonu, compose portunun loopback'e çekilmesi, API ayar değişikliklerine izinli liste | Kimlik doğrulaması olmayan yerel bir API'nin gerçekçi saldırı yüzeyi | 06 ✅ |
| EK-13 | Bulgulara MITRE ATT&CK etiketi (rapor, API, panel) ve ATT&CK Navigator katmanı dışa aktarımı | Bulgular SOC'un ortak diliyle aranıp dosyalanabilir | 06 ✅ |
| EK-14 | API anahtarı ve rol tabanlı yetkilendirme (viewer / analyst / admin), anahtar CLI'ı, panelde anahtar girişi, kapalıyken ağa açılmayı reddeden `serve` (ADR-13) | Rehberin önerdiği "RBAC"; ağa açılabilen bir API'nin ön şartı | 06 ✅ |
| EK-15 | Çalıştırma başına PDF rapor: özet, sıralı bulgular, katkı çubukları, parmak izi; deterministik baytlar; girdiden gelen biçimlendirme etkisiz | Rehberin önerdiği "PDF raporlama"; paneli açmayacak birine verilecek belge | 06 ✅ |
| EK-16 | AI destekli açıklama: yerel model (yalnızca loopback, yönlendirme yok), çıktıdaki her sayı ve kimlik bulguyla karşılaştırılır, puan iddiası puanla eşleşmeli; model yoksa kural tabanlı metin (ADR-14) | Rehberin önerdiği "AI destekli açıklama"; puanı değiştirmeden okunabilirlik, veriyi dışarı çıkarmadan | 06 ✅ |
| EK-17 | Analist kararı: gerçek tehdit / yanlış alarm + gerekçe, eklenen geçmiş, kural başına isabet; API, CLI ve panel (ADR-15) | Ölçekte kalan yanlış alarmları yönetilebilir kılar; rehberde yok | 06 ✅ |
| EK-18 | Kanıt zaman çizelgesi: bulgunun arkasındaki olaylar, varlık başına bir şerit; API, CLI, panel | Puanın gerekçesi kadar kanıtın kendisi de görünmeli; saldırının deseni şekilden okunur | 06 ✅ |
| EK-19 | Eşik duyarlılığı: her eşiğin yakınındaki değerlerde bulgular nasıl değişir; CLI, üretilen gerekçe dokümanı, CI denetimi (ADR-16) | "Neden bu eşik?" sorusunu görüşle değil ölçümle yanıtlar; ölçülmeyen iki ayarı buldu | 06 ✅ |
| EK-20 | P-8 ve P-9: birçok makineye ya da saatlere yayılmış başarısız girişler; çekirdek değişmeden iki eklenti | Önceki kurallar hesap ve varlık başına, dakikalar içinde sayıyordu | 06 ✅ |
| EK-21 | P-1 bulgularında "yazım hatası olabilir" işareti ve benchmark varsayımının duyarlılık ölçümü (ADR-17) | Yanlış alarmların çoğu P-1; zorunlu kuralı bozmadan analistin işini azaltır | 06 ✅ |
| EK-22 | PostgreSQL desteği: tek repository, iki veritabanı; aynı testler CI'da ikisinde de (ADR-18) | "Adaptör değişir, çekirdek değişmez" iddiasını kanıta çevirir; bulduğu yarış hatası SQLite'ta da vardı | 06 ✅ |
| EK-24 | AI açıklamasının GitHub'ın makinesinde üç gerçek modelle denenmesi; yanıtlar test verisi oldu | Sahte sunucu yalnızca bizim hayal ettiğimizi sınıyordu; gerçek modeller üç hata buldu | 06 ✅ |
| EK-23 | Eklenti geliştirici araçları: `plugins new` (kurulabilir paket), `plugins check` (sözleşme denetimi), yerleşik kuralların adının korunması | Rehberin önerdiği "geliştiriciye açık eklenti arayüzü"; CI her seferinde ayrı bir paket kurar | 06 ✅ |

---

## Bilinen eksikler ve riskler

| Risk | Etki | Azaltma |
|---|---|---|
| Ortak değerlendirme paketi henüz gelmedi | Kabul testleri kesinleşmedi | Sözleşmeye göre yazıldı; paket gelince sürüm sabitlenir |
| AIT veri seti 3.4 GB ve CC BY-NC-SA | Repoya konamaz, CI'da indirilemez | Veri repo dışı; `scripts/fetch_ait.py` indirir, Zenodo'nun yayımladığı MD5 ile doğrular ve yalnızca `auth.log` dosyalarını etiketleriyle `data/external/ait/` altına çıkarır; atıf betikte. CI küçük sentetik örnekle çalışır |
| 14 günün 4'ü yılbaşına denk geliyor | Faz 05 sıkışabilir | Faz 05 işlerinin bir kısmı Faz 03-04 içinde öne çekildi |
| Kapsam şişmesi (bonus özellikler) | Zorunlu işlevler zayıf kalabilir | Bonuslar yalnızca ilgili faz çıkış ölçütü karşılandıktan sonra |

---

## Sürüm planı

| Sürüm | İçerik | Hedef |
|---|---|---|
| v0.1.0 | Faz 01-02 çıktıları: dokümanlar, iskelet, şema | 21 Aralık ✅ |
| v0.2.0 | Faz 03: çekirdek, eklentiler, korelasyon, risk, veritabanı | 21 Aralık ✅ |
| v0.3.0 | Faz 04: API, asenkron, rapor, Docker, parmak izi | 21 Aralık ✅ |
| v0.4.0 | Faz 05: testler, CI, ölçüm düzeneği, güvenlik | 21 Aralık ✅ |
| v0.5.0 | Web paneli, kaynak izin listesi, demo veri seti | 21 Aralık ✅ |
| v0.6.0 | NFR-3 ölçümü; ölçekte bulunan 3 hatanın düzeltilmesi (ADR-9, 10, 11) | 21 Aralık ✅ |
| v0.7.0 | `auth.log` adaptörü (EK-6), testlerin testi, sabit bağımlılıklı imaj, paylaşılabilir üreteç | 21 Aralık ✅ |
| v1.0.0 | Teslim: dokümanlar, PDF rapor, demo | 3 Ocak ⬜ |

**Takvim notu.** Faz 01-05 planlanandan önce tamamlandı. Kazanılan süre şuraya
gidiyor: ~~EK-6 ham log adaptörü~~ ✅, ~~NFR-3 performans ölçümü~~ ✅, senaryo kütüphanesinin
büyütülmesi, teknik PDF rapor, demo kaydı ve savunma provası. Erken bitirmek
hedef değil; **kalan süreyi ölçülmemiş maddelere harcamak** hedef.
