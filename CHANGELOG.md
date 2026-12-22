# CHANGELOG

Bu projenin tüm önemli değişiklikleri bu dosyada tutulur.
Biçim [Keep a Changelog](https://keepachangelog.com/) esas alınarak,
sürümleme [Semantic Versioning](https://semver.org/) ile yapılır.

## [Unreleased]

### Security
- CI: bütün işlerde salt okunur token, GitHub eylemleri commit kimliğine sabit,
  checkout token'ı diskte bırakılmıyor. Eksik `permissions` bloğunu CIWarden buldu;
  aynı araç artık her push'ta iş akışlarını denetliyor

## [0.17.0] — 2026-12-22

### Fixed
- AI açıklamasını denetleyen kod birime bitişik sayıları ("180s") görmüyordu: doğru
  yanıtları işaretliyor, uydurma "99s"yi kaçırıyordu
- Model yanıtının uzunluk sınırı yoktu; varsayılan süre (30 sn) ekran kartsız makinede yetmiyordu

### Changed
- Puanı en çok yükselten katkılar modele hazır sıralı verilir

### Added
- `real-model.yml` ve `scripts/try_real_model.py`: açıklama üç gerçek modelle denendi (EK-24)
- `TESLIM.md`: rehberin her maddesi ve kanıtının yeri; bağlantıları bir test denetler
- `docs/DEMO.mp4`: v0.16.0 ile kaydedilmiş 4 dk 35 sn'lik demo

## [0.16.0] — 2026-12-22

### Added
- **PostgreSQL desteği** (`--db postgresql://…`, `[postgres]` eki,
  `docker-compose.postgres.yml`). SQLite varsayılan kalır (EK-22, ADR-18)
- `phantom-core plugins new` ve `plugins check`: kuralı kendi paketinde yazma araçları (EK-23)
- CI: entegrasyon ve kabul testleri PostgreSQL 16'da; ayrı paketteki kural; PostgreSQL'li compose

### Fixed
- Aynı anda başlayan iki aynı analizden biri `UNIQUE constraint failed` ile çöküyordu
- `PHANTOM_CORE_DB` ve `storage.database_url` belgeliydi ama hiçbir kod okumuyordu
- Kurulan bir eklenti yerleşik bir kuralın kimliğini alıp onu sessizce değiştirebiliyordu
- AI günlüğünde 18 kayıtta gerçek commit ve test sonucu eksikti; artık bir test denetliyor

### Changed
- Docker imajı veritabanı yolunu `PHANTOM_CORE_DB`'den alır

## [0.15.0] — 2026-12-22

### Added
- P-1 bulgularında ön değerlendirme: hataların arasında başarılı giriş varsa "yazım
  hatası olabilir" işareti. JSON, CSV, PDF, API, `triage list` ve panelde; panelde
  gizleme kutusu. Bulgu ve puan değişmez (EK-21, ADR-17)
- `benchmark.py --retry-rate`: sonucun üretecin temel varsayımına ne kadar bağlı
  olduğunu ölçer. Yanılanların yarısı giremezse precision 0,12'ye iner (TEST_REPORT 9.3)

### Changed
- CSV raporuna `hint` sütunu eklendi (son sütun)

## [0.14.0] — 2026-12-22

### Added
- Yeni kural **P-8** `account_pressure`: bir hesabın başarısız girişlerini bütün
  varlıklarda toplayarak sayar (EK-20)
- Yeni kural **P-9** `slow_spray`: saatlere yayılmış parola püskürtme. Parolasını yanlış
  yazıp sonra giren kişileri saymaz
- Üç etiketli senaryo; biri yoğun bir pazartesi sabahının sessiz kalması gereken hali.
  Çekirdekte değişen satır yok, 20 sentetik günde iki kuraldan yanlış alarm yok

### Fixed
- **Ölçekte tespit rakamı düzeltildi:** precision ortalama 0,79 → **0,68**, yanlış alarm
  0-4 → **0-9**. Önceki değer 5 tohuma dayanıyordu, şimdi 20 (AIL-034)

## [0.13.0] — 2026-12-22

### Added
- **Eşik duyarlılığı (ADR-16, EK-19):** `phantom-core sensitivity DOSYA` her tespit
  eşiği için "yakınındaki hangi değerde bir bulgu kaybolur ya da eklenir"
  sorusunu kendi verinizde yanıtlar; hiçbir şey kaydetmez
- `docs/ESIKLER.md` ve onu üreten `scripts/threshold_report.py`: her varsayılanın
  neden orada durduğu, etiketli senaryolarda ve 60 bin olayda ölçülerek
- Dört yeni etiketli senaryo (`threshold_*`). İki ayar
  (`spray_benign_success_ratio`, `lateral_rare_max_accesses`) o güne kadar hiçbir
  senaryoda etkisizdi, yani ölçülmüyordu (AIL-032). Varsayılanlar değişmedi
- CI denetimi: her eşik senaryolarda en iyi değerlerden biri olmalı, yalnızca o
  tek değerde çalışmamalı ve en az bir senaryoda fark yaratmalı

### Fixed
- README ve teknik rapordaki integration testi sayısı eski kalmıştı (157 → 171)

## [0.12.0] — 2026-12-22

### Added
- **Kanıt zaman çizelgesi (EK-18):** `…/findings/{id}/evidence`, `phantom-core
  evidence`, panelde varlık başına bir şerit ve olay tablosu. Önceden yalnızca
  olay kimlikleri görünüyordu

### Security
- Logdan gelen aktör ve varlık adları CLI'da ham yazdırılıyordu: içindeki bir
  kaçış dizisi ekranı silebilir ya da sahte bir satır çizebilirdi. `diff` ve
  `explain` de etkileniyordu. Artık bütün insan çıktısı tek işlevden geçer (AIL-031)

## [0.11.0] — 2026-12-22

### Added
- **Analist kararı (ADR-15, EK-17):** bulguya "gerçek tehdit" / "yanlış alarm" ve
  gerekçe; `…/findings/{id}/decisions`, `/api/v1/triage/summary`, `phantom-core
  triage set|list|history|summary`, panelde karar bölümü. Puanı, parmak izini ve
  raporları değiştirmez; yeniden çalıştırmada korunur; aynı olay kimliklerini
  kullanan başka veriye taşınmaz (AIL-030)

### Security
- Yazma isteği yapan her uç artık varsayılan olarak `analyst` rolü ister. Önceki
  kural yalnızca `POST /api/v1/analyses` yolunu tanıyordu; eklenen her yeni yazma
  ucu viewer'a açık kalırdı

## [0.10.0] — 2026-12-21

### Added
- **AI destekli açıklama (ADR-14, EK-16):** `GET …/findings/{id}/explanation`,
  panelde "Açıkla", `phantom-core explain`. Varsayılan kural tabanlı; `explain`
  açıkken yalnızca yerel (loopback) Ollama uyumlu model. Çıktıdaki sayılar,
  kimlikler ve puan iddiası bulguyla doğrulanır; puanı ve parmak izini asla
  değiştirmez. Rehberin önerdiği yedi ek maddenin yedisi de tamam

### Fixed
- Kuyruktaki iş `GET` ile 404 dönüyordu; veri okunmadan başarısız olan iş hiç
  görünmüyordu; yeniden başlatmada kuyruktaki iş iz bırakmadan kayboluyordu.
  Yeni `jobs` tablosu işi kimliği verildiği anda kaydeder (AIL-028)

### Changed
- Parmak izinin konfigürasyon özeti artık `api`, `logging`, `storage` ve
  `explain` bölümlerini kapsamaz: API anahtarlarını ya da hata ayıklama logunu
  açmak farklı bir analiz değildir. Eski çalıştırmaların `config_hash` değeri
  bu sürümle üretilenlerle eşleşmez (AIL-027)

## [0.9.0] — 2026-12-21

### Added
- **PDF rapor (EK-15):** `--report pdf --out FILE`, `?format=pdf`, panelde "PDF
  rapor". Özet, parmak izi, puana göre bulgu tablosu, en yüksek puanlı 25 bulgu
  için katkı çubukları ve gerekçeler, eklenti durumları. Aynı çalıştırma aynı
  baytları üretir. `pip install "phantom-core[pdf]"`; DejaVu fontları pakette
  (Türkçe karakterler için)
- Docker imajı ve kilit dosyası `[pdf]` ekiyle; CI duman testi PDF indirir

### Security
- PDF raporunda girdiden gelen metin XML-kaçışlanır: reportlab'ın `<img>`
  etiketi diskten dosya okuyabiliyordu (AIL-026)

## [0.8.0] — 2026-12-21

### Security
- **API anahtarları ve roller (ADR-13, EK-14):** `viewer` okur, `analyst` analiz
  başlatır, `admin` `config_overrides` gönderir. Varsayılan kapalı
  (`api.auth.enabled`, `serve --auth`). Sırrın yalnızca SHA-256'sı saklanır,
  karşılaştırma sabit sürede yapılır, anahtar loglanmaz, dakikada 10 hatadan
  sonra `429`. `phantom-core keys create|list|revoke`; `GET /api/v1/whoami`;
  panelde anahtar girişi ve role göre pasif düğme
- `serve`, anahtarlar kapalıyken loopback dışına dinlemeyi reddeder;
  `--allow-unauthenticated` açık tercih. Docker imajı bu bayrakla başlar ve portu
  yalnızca ana makinenin loopback'inde yayınlar
- DNS rebinding: API yalnızca `api.allowed_hosts` içindeki Host adlarına cevap
  verir (varsayılan loopback); diğerleri `400 HOST_NOT_ALLOWED`. `serve
  --allow-host NAME` eklendi
- `docker-compose.yml` portu yalnızca `127.0.0.1` üzerinde yayınlar
- CSV raporunda formül enjeksiyonu engellendi (OWASP "CSV Injection")
- API `config_overrides` yalnızca `api.allowed_overrides` listesindeki ayarları
  aralığı içinde kabul eder; diğerleri `400 OVERRIDE_NOT_ALLOWED`

### Changed
- README'nin tespit kalitesi satırı önce ölçekteki ölçümü (precision ort. 0,79)
  söyler; 11 senaryodaki F1 1.000 kütüphanenin tavanı olarak etiketli

### Added
- Bulgulara MITRE ATT&CK etiketi: JSON raporu ve API'de `attack`, CSV'de
  `attack_techniques` sütunu, panelde seçili bulgunun teknikleri
- `--report attack-layer` / `?format=attack-layer`: bulguların tekniklerini
  MITRE ATT&CK Navigator katmanı (biçim 4.5) olarak verir
- `scripts/fetch_ait.py`: AIT veri setini indirir, Zenodo MD5'iyle doğrular,
  yalnızca `auth.log` dosyalarını etiketleriyle `data/external/ait/` altına çıkarır
- `docs/TEKNIK_RAPOR.pdf` ve onu üreten `scripts/build_report.py`: sürüm, commit
  ve rehber örneğinin puan tablosu koddan alınır, elle yazılmaz
## [0.7.0] — 2026-12-21

### Added
- **`auth.log` adaptörü (EK-6):** sshd ve sudo satırlarını sözleşmeye çevirip
  aynı doğrulayıcıdan geçirir. ISO 8601 ve RFC 3164 damgaları; `--format sshd`,
  `--year`, `--tz`; API'de `type: "sshd"`. Sentetik örnekler `data/samples/auth*.log`
- ADR-12: yılsız/dilimsiz syslog damgası tahmin edilmez
- Hypothesis özellik testleri (`tests/unit/test_properties.py`)
- Doküman = davranış testleri: README ve ARCHITECTURE'daki sayılar, uç noktalar,
  kurallar ve konfig alıntısı kodla karşılaştırılır
- `scripts/generate_benchmark_data.py`: başka projelere kopyalanabilen, yalnızca
  stdlib kullanan, etiketli benchmark üreteci; `benchmark.py` artık bunu kullanıyor
- `requirements/runtime.lock`: Docker imajı sabit sürümlerden kurulur

### Changed
- `AI_USAGE_LOG.md` ve `AI_GUIDELINES.md`: AI'ın bu projede fiilen nasıl
  kullanıldığı düzeltildi (AIL-019)
- ARCHITECTURE §12 konfig alıntısı gerçek konfigden üretildi
- Paket lisans metadatası SPDX ifadesine geçti (`setuptools>=77`); Windows'ta
  IANA saat dilimleri için `tzdata`

## [0.6.0] — 2026-12-21

### Added
- `scripts/benchmark.py`: sabit tohumlu, 100 bin olaylık gerçekçi bir gün ve
  içine gömülmüş 4 saldırı. Süre, doğru ve yanlış alarm, precision ve sıralama
  ölçülüyor. **NFR-3 karşılandı:** ortalama 5,4 sn
- `rule_prior` — sekizinci risk katkısı: kural başına yapılandırılmış örüntü
  önceliği (ADR-11)
- `tests/quality/test_scale_quality.py`: ölçekte kalite için CI regresyon koruması
- `distinct_value_windows` / `distinct_asset_windows` pencere yardımcıları

### Changed
- **Olay grafiği:** varlık kenarları yalnızca başarısız girişler arasında
  kuruluyor. 100 bin olayda en büyük incident 91.415 → 79 (ADR-9)
- **P-2 yatay hareket:** 10 dakika içinde, o aktör için **nadir** olan ≥3
  varlığa erişim. 100 bin olayda yanlış alarm 598 → 0 (ADR-10)
- Pozitif katkı bütçesi 100 → 125, `S_max` puanı 89,16 → 93,78; τ değişmedi
- Rehberin çalışılmış örneği değişmedi (55,46), çünkü P-1'in önceliği 0

### Measured
- 100 bin olay, 5 tohum: 4/4 saldırı her seferde yakalandı; yanlış alarm 0-4;
  ortalama precision 0,79. Aynı veride başlangıç durumu: 600 yanlış alarm,
  precision 0,01

## [0.5.0] — 2026-12-21

### Added
- **Web paneli** (`/dashboard`): çalıştırmalar, sayımlar, bulgular, seçili
  bulgunun 7 katkısının işaretli çubuk grafiği ve gerekçeleri, olay zincirleri,
  reddedilen kayıtlar, iki çalıştırma arasındaki fark ve farkın kaynağı.
  Harici bağımlılık yok: CDN, çerçeve ve derleme adımı kullanılmıyor.
- `GET /api/v1/sources`: izinli dizinlerdeki olay dosyaları
- Kaynak dosya izin listesi (`api.allowed_source_dirs`, ADR-8). Yol önce
  çözümleniyor, `../` ve dışarı işaret eden sembolik bağlar `SOURCE_FORBIDDEN`
  (403) ile reddediliyor
- Güvenlik başlıkları: sıkı CSP (`unsafe-inline` yok), `X-Frame-Options`,
  `X-Content-Type-Options`, `Referrer-Policy`
- `data/samples/demo.json` ve `scripts/build_demo_dataset.py`: 11 senaryo tek
  akışta, 9 bulgu
- 18 yeni test: panel servisi, güvenlik başlıkları, izin listesi, yol
  geçişi, sembolik bağ, XSS hijyeni, sürüm tutarlılığı

### Changed
- Sürüm numaraları hizalandı: `pyproject.toml` 0.1.0 ve paket 0.2.0 idi, artık
  ikisi de 0.5.0; bir test ikisinin eşit kalmasını zorluyor (AIL-015)
- SECURITY.md'deki "dosya yolu güveni" sınırlaması kapatıldı

## [0.4.0] — 2026-12-21

### Added — Faz 03 (çekirdek)
- Domain tipleri: `Event`, `Finding`, `Incident`, `RiskScore`, `Contribution`,
  `RunMeta`, `Fingerprint` — tümü değişmez (frozen)
- `DataCollector`: şema doğrulama, UTC normalleştirme, tekilleştirme; bir kaydın
  **her** ihlal sebebini raporlar
- CSV ve JSON okuyucular (JSON dizi ve JSON Lines); 512 MiB girdi sınırı
- `GraphCorrelator`: olay grafiği, union-find oturumlama, P-2 yatay hareket,
  P-3 püskürtme, P-4 ele geçirme zinciri
- `ExplainableRiskModel`: 7 adlandırılmış katkı, doygunluk sınırlaması,
  şablondan üretilen deterministik gerekçeler
- Eklentiler: `failed_login_threshold` (P-1), `post_access_activity` (P-5)
- `SqliteAnalysisRepository`: 12 tablo, idempotent yazım, Welford taban çizgisi
- Merkezi JSON loglama; CLI (`analyze`, `runs`, `diff`, `plugins`, `serve`)

### Added — Faz 04 (entegrasyon)
- FastAPI tabanlı REST API; 9 uç, yapılandırılmış hata sözleşmesi
- `AsyncioJobQueue`: süreç içi iş kuyruğu, veritabanında kalıcı durum,
  orphan kurtarma
- JSON ve CSV rapor yazıcıları
- Çalıştırma parmak izi (5 bileşen) ve `runs diff` ile fark atfetme
- Çok aşamalı Dockerfile (root olmayan kullanıcı) ve docker-compose

### Added — Faz 05 (kalite ve güvenlik)
- 168 test: 113 birim, 44 entegrasyon, 7 kabul, 4 kalite ölçümü
- Eklenti uyum test takımı (EK-5): her eklenti determinizm, saflık, kanıt
  bütünlüğü ve izolasyon testlerini geçmek zorunda
- Bağımlılık sınırı testleri: ADR-1 artık iddia değil, kontrol
- Tespit kalitesi ölçüm düzeneği (EK-4): 11 etiketli senaryo, precision/recall/F1
- GitHub Actions: Ubuntu + Windows × Python 3.10/3.13, statik analiz, CLI kabul
  doğrulaması, Docker duman testi
- `SECURITY.md`, `TEST_REPORT.md`
- Yeni kural **P-6** `sustained_pressure`: uzun pencereli süreklilik tespiti
- Yeni kural **P-7**: filo çapında püskürtme (≥8 aktör, ≥2 varlık)
- Paylaşılan terminal bastırma sezgiseli: başarısız aktörlerin ≥%60'ı sonradan
  başarılı olursa P-3/P-7 susar

### Changed
- `create_run` artık `INSERT OR REPLACE` yerine upsert kullanıyor (AIL-010)
- Kayan pencere kümeleri yalnızca gerçek çakışmada birleşiyor (AIL-009)
- Taban çizgisi öğrenmesi varsayılan olarak kapalı; açıkken parmak izine giriyor
  (ADR-7, AIL-007)
- `risk.tau` 60.0 → 45.0 (AIL-005)
- P-1 korelatörden `failed_login_threshold` eklentisine taşındı (AIL-008)
- Pencere yardımcıları `correlate` paketinden `domain/windows.py` içine taşındı,
  böylece eklenti sözleşmesi fiilen de doğru (AIL-008)

### Fixed
- İş kuyruğunda çift `task_done()` çağrısı (AIL-011)
- `mypy --strict` altındaki 22 tip hatası; konfigürasyon dönüştürücüleri tipli
  hale getirildi

### Measured
- Satır kapsamı %90 (eşik %85)
- Tespit kalitesi: precision 1.000, recall 1.000, F1 1.000 — ilk ölçüm 0.824 idi;
  üç boşluk kapatıldı (TEST_REPORT bölüm 5.2)

## [0.1.0 – 0.3.0] — 2026-12-21 · Faz 01–02 (planlama ve tasarım)

Bu maddeler sürüm etiketi almadan önce "Unreleased" altında birikmişti; v0.8.0'da
kendi bölümlerine taşındı.

### Added
- Faz 01 çıktıları: `REQUIREMENTS.md`, `ROADMAP.md`, `AI_GUIDELINES.md`,
  `AI_USAGE_LOG.md`
- Repo iskeleti, MIT lisansı, paket yapılandırması (`pyproject.toml`)
- Veri sözleşmesine uygun kabul örneği: `data/samples/acceptance.csv` ve
  `acceptance.json` (rehberdeki 7 satırlık senaryo)

### Decided
- Harici veri seti (AIT Log Data Set v1.1) birincil girdi **değil**; adaptör
  üzerinden bağlanacak, repoya konmayacak (bkz. AI_USAGE_LOG AIL-002)
- Risk puanında klipleme yerine doygunluk sınırlaması (bkz. AIL-003)

### Added (Faz 02)
- `ARCHITECTURE.md`: bileşen ve dizi diyagramları (mermaid), modül sorumluluk
  tablosu, domain tipleri, SQLite şeması (DDL), veri akışı, korelasyon ve risk
  algoritması, eklenti sözleşmesi, REST API taslağı ve hata sözleşmesi
- `config/default.yaml`: tüm eşikler yapılandırmadan; kodda sabit eşik yok
- `scripts/risk_scale_check.py`: risk ölçeğinin monotonluk, sınır ve
  doygunluk davranışını çalıştırılabilir biçimde doğrular

### Changed
- `risk.tau` 60.0 → 45.0. Gerekçe: τ=60 ile ulaşılabilir en yüksek puan 81.1
  çıkıyor ve `critical` eşiği (80) pratikte erişilemez kalıyordu (AIL-005)

### Fixed
- ARCHITECTURE 7.2'deki "doygunluk fonksiyonu hiçbir zaman 100'e ulaşmaz"
  iddiası düzeltildi: float64'te S ≈ 1685'ten itibaren puan tam olarak 100.0
  oluyor. Pratik sınır ve yeniden ayarlama koşulu dokümana yazıldı (AIL-005)
