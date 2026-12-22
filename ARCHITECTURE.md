# ARCHITECTURE — Phantom Core

**Sürüm:** 0.2.0-draft · Faz 02 çıktısı
**Tarih:** 2026-12-21
**Önkoşul:** [REQUIREMENTS.md](REQUIREMENTS.md)

---

## 1. Mimari hedef

Gereksinim dokümanındaki iki madde mimariyi belirliyor:

- **US-06 / FR-2.1:** Yeni analiz eklentisi, çekirdek kodu değiştirilmeden eklenebilmeli.
- **FR-5.2:** Veritabanı değişimi çekirdeği etkilememeli.

Bu iki madde "iyi olsa güzel olur" cinsinden değil; **kabul ölçütü git diff ile
kanıtlanacak** maddeler. Dolayısıyla mimari, bu ayrışmayı bir kural (convention)
olarak değil, **yapısal garanti** olarak vermek zorunda.

---

## 2. İki mimari alternatif ve karar

### Alternatif A — Klasik katmanlı mimari

```
api/  →  services/  →  repositories/  →  sqlite
```

Her katman bir alttakini doğrudan import eder.

| | |
|---|---|
| **Avantaj** | Az dosya, düşük soyutlama, hızlı başlangıç; küçük ekipte okunması kolay |
| **Risk** | `services` doğrudan `repositories.sqlite` import eder; PostgreSQL'e geçiş servis katmanına dokunur (FR-5.2 ihlali). Eklentiler çekirdek tarafından concrete modül olarak import edilir; yeni eklenti `engine.py` değişikliği gerektirir (US-06 ihlali) |
| **Maliyet** | Başlangıç maliyeti en düşük; değişiklik maliyeti her yeni eklenti/veritabanıyla artar |
| **Test** | Servis testleri gerçek veritabanı ister; birim testi yavaşlar |

### Alternatif B — Hexagonal (ports & adapters)

```
            ┌──────────── adapters (dışarı) ────────────┐
   CSV/JSON │                                            │ FastAPI
   SQLite   │   ports (Protocol)  ←  core  →  domain      │ JSON/CSV rapor
            └────────────────────────────────────────────┘
```

`domain` ve `core` yalnızca `ports` altındaki `Protocol` tiplerini tanır.
Tüm somut gerçekleştirimler (dosya okuyucu, SQLite, HTTP, rapor yazıcı)
adaptördür ve bağımlılık **içeri doğru** akar.

| | |
|---|---|
| **Avantaj** | Eklenti eklemek çekirdeği değiştirmez — bu bir yapısal sonuç, disiplin meselesi değil. İki içe aktarım biçimi ve iki veritabanı seçeneği yalnızca adaptör. Birim testleri bellek içi sahte (fake) adaptörlerle veritabanısız koşar |
| **Risk** | Daha fazla dosya ve bir kademe dolaylılık; bağımlılık bağlama (composition root) gerekir; küçük projede fazla mühendislik görünebilir |
| **Maliyet** | Başlangıçta ~1 gün ek iş (port tanımları + bağlama); sonrasında her yeni adaptör sabit maliyet |
| **Test** | Çekirdek testleri altyapısız; entegrasyon testleri yalnızca adaptörler için |

### Alternatif C — Olay güdümlü boru hattı (mesaj kuyruğu) — *reddedildi*

Her aşama (ingest / analyze / correlate / risk) ayrı tüketici, aralarında broker.

**Red gerekçesi:** Gereksinimlerde dağıtık çalışma **kapsam dışı** (bölüm 6).
Broker bağımlılığı (Redis/RabbitMQ) kurulumu "3 komutla çalışır" (NFR-4)
şartını bozar ve CI'ya servis bağımlılığı ekler. Asenkronluk gereksinimi
"API isteğini bloklamamak" (FR-8.1) ile sınırlı; bunun için broker gerekmez.

### ADR-1 — Karar: **Alternatif B (hexagonal)**

**Gerekçe.** Projenin iki kabul ölçütü doğrudan bağımlılık yönüyle ilgili
(US-06, FR-5.2). Katmanlı mimaride bu ölçütler ancak geliştiricinin dikkatiyle
korunur ve bir import satırıyla sessizce bozulabilir. Hexagonal mimaride
çekirdeğin adaptörleri import etmemesi testle zorlanabilir hale gelir
(`tests/unit/test_dependency_boundaries.py`: `phantom_core.domain` ve
`phantom_core.core` modüllerinin import grafiğinde hiçbir adaptör modülü
bulunmamalı).

**Kabul edilen bedel.** Dosya sayısı ve bir kademe dolaylılık. Bu bedel,
gereksinimlerdeki genişletme maddeleri (EK-5, EK-6) iki ayrı adaptör daha
eklediği için zaten amorti ediliyor.

---

## 3. Bileşen görünümü

```mermaid
flowchart LR
    subgraph adapters_in["Girdi adaptörleri"]
        CSV[CsvEventSource]
        JSON[JsonEventSource]
        AIT[RawLogAdapter · EK-6]
    end

    subgraph core["Çekirdek · altyapı tanımaz"]
        ENG[AnalysisEngine]
        COL[DataCollector<br/>doğrulama · normalleştirme · tekilleştirme]
        PM[PluginManager]
        COR[CorrelationEngine<br/>olay grafiği]
        RSK[RiskEngine<br/>katkı bazlı puanlama]
        FP[RunFingerprint · EK-3]
    end

    subgraph domain["Domain · saf tipler"]
        MODELS[Event · Finding · Incident<br/>Contribution · RiskScore · RunMeta]
    end

    subgraph plugins["Analiz eklentileri"]
        P1[failed_login_threshold]
        P2[post_access_activity]
        PN[… yeni eklenti]
    end

    subgraph adapters_out["Çıktı adaptörleri"]
        DB[(SqliteRepository)]
        REP[Json/CsvReportWriter]
        API[FastAPI · /api/v1]
        JOB[AsyncioJobQueue]
    end

    CSV --> COL
    JSON --> COL
    AIT --> COL
    COL --> ENG
    ENG --> PM --> plugins
    plugins --> ENG
    ENG --> COR --> RSK --> ENG
    ENG --> FP
    ENG --> DB
    ENG --> REP
    API --> JOB --> ENG
    core -.kullanır.-> domain
```

**Okuma kuralı:** Ok yönü bağımlılık yönüdür. `core` ve `domain` kutularından
dışarı çıkan hiçbir `import` yoktur; adaptörler içeriyi import eder, tersi değil.

### 3.1 Modül sorumlulukları

| Modül | Paket | Sorumluluk | Bağımlılık |
|---|---|---|---|
| Domain | `phantom_core.domain` | Değişmez veri tipleri ve alan hataları | yalnızca stdlib |
| Ports | `phantom_core.ports` | `Protocol` arayüzleri | yalnızca `domain` |
| Core Engine | `phantom_core.core.engine` | Akışı yürütür, durum ve hata iletir | `domain`, `ports` |
| Data Collector | `phantom_core.ingest.collector` | Şema/tip kontrolü, normalleştirme, tekilleştirme | `domain`, `ports` |
| Readers (adaptör) | `phantom_core.ingest.readers` | CSV/JSON okuma, biçim kaydı (`source_for`) | `ports` |
| sshd adaptörü | `phantom_core.ingest.syslog_auth` | Ham `auth.log` satırlarını sözleşme kaydına çevirir (ADR-12) | `ports`, stdlib |
| Plugin Manager | `phantom_core.plugins.manager` | Eklenti keşfi ve konfigden seçim | `ports` |
| Correlation | `phantom_core.correlate.graph` | Olay grafiği, bileşenler, zincir örüntüleri | `domain` |
| Risk | `phantom_core.risk.model` | Katkı üretimi, doygunluk, gerekçe | `domain` |
| Persist | `phantom_core.persist.repository` | Repository, ortak SQL ve şema (ADR-18) | `ports` |
| Veritabanı | `phantom_core.persist.database` | SQLite ve PostgreSQL farkları: bağlantı, yazma kilidi, tipler | `sqlite3`, isteğe bağlı `psycopg` |
| Report | `phantom_core.report` | JSON/CSV serileştirme | `domain`, `ports` |
| API | `phantom_core.api` | HTTP uçları, iş başlatma, hata eşleme | `ports`, FastAPI |
| Observability | `phantom_core.observability` | Yapılandırılmış log, `run_id` bağlamı | stdlib |

---

## 4. Veri modeli

### 4.1 Domain tipleri

```python
@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    timestamp: datetime      # tz-aware, UTC
    source: str
    asset_id: str
    event_type: str
    severity: int            # 0-4
    actor: str

@dataclass(frozen=True, slots=True)
class RejectedRecord:
    line_no: int
    raw: Mapping[str, str]
    reasons: tuple[str, ...]      # birden fazla ihlal aynı anda raporlanır

@dataclass(frozen=True, slots=True)
class Contribution:
    name: str                # "severity_base", "volume", ...
    value: float             # imzalı; negatif olabilir
    weight: float
    inputs: Mapping[str, float | str]
    reason: str              # şablondan deterministik üretilir

@dataclass(frozen=True, slots=True)
class RiskScore:
    raw: float               # katkıların toplamı (doygunluk öncesi)
    score: float             # 0-100
    level: str               # info | low | medium | high | critical
    contributions: tuple[Contribution, ...]

@dataclass(frozen=True, slots=True)
class Finding:
    finding_id: str          # içerik türevli, run'dan bağımsız
    rule_id: str
    plugin: str
    title: str
    evidence: tuple[str, ...]        # event_id listesi, sıralı
    incident_id: str | None
    risk: RiskScore

@dataclass(frozen=True, slots=True)
class Incident:
    incident_id: str
    actors: frozenset[str]
    assets: frozenset[str]
    started_at: datetime
    ended_at: datetime
    stages: tuple[str, ...]          # recon_access | access | post_access
    event_ids: tuple[str, ...]
```

**`finding_id` neden run'dan bağımsız:** `sha256(rule_id | "\x00".join(sorted(evidence)))[:16]`.
Aynı veri aynı bulgu kimliğini üretir; bu hem tekrar çalıştırmada kayıt
katlanmasını engeller (AC-6) hem de iki çalıştırmanın karşılaştırılmasını
mümkün kılar (US-08).

### 4.2 Veritabanı şeması

```sql
CREATE TABLE runs (
    run_id          TEXT PRIMARY KEY,
    fingerprint     TEXT NOT NULL UNIQUE,
    created_at      TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN
                      ('queued','running','completed','failed')),
    data_hash       TEXT NOT NULL,
    config_hash     TEXT NOT NULL,
    ruleset_version TEXT NOT NULL,
    code_version    TEXT NOT NULL,
    reference_time  TEXT,
    valid_count     INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    invalid_count   INTEGER NOT NULL DEFAULT 0,
    error_code      TEXT,
    error_message   TEXT
);

CREATE TABLE events (
    run_id     TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    event_id   TEXT NOT NULL,
    timestamp  TEXT NOT NULL,
    source     TEXT NOT NULL,
    asset_id   TEXT NOT NULL,
    event_type TEXT NOT NULL,
    severity   INTEGER NOT NULL CHECK (severity BETWEEN 0 AND 4),
    actor      TEXT NOT NULL,
    PRIMARY KEY (run_id, event_id)
);
CREATE INDEX idx_events_actor_time ON events(run_id, actor, timestamp);
CREATE INDEX idx_events_asset_time ON events(run_id, asset_id, timestamp);

CREATE TABLE rejected_records (
    run_id   TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    line_no  INTEGER NOT NULL,
    raw      TEXT NOT NULL,
    reasons  TEXT NOT NULL,
    PRIMARY KEY (run_id, line_no)
);

CREATE TABLE incidents (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    incident_id TEXT NOT NULL,
    actors      TEXT NOT NULL,
    assets      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    ended_at    TEXT NOT NULL,
    stages      TEXT NOT NULL,
    PRIMARY KEY (run_id, incident_id)
);

CREATE TABLE findings (
    run_id         TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    finding_id     TEXT NOT NULL,
    incident_id    TEXT,
    rule_id        TEXT NOT NULL,
    plugin         TEXT NOT NULL,
    title          TEXT NOT NULL,
    level          TEXT NOT NULL,
    score          REAL NOT NULL CHECK (score BETWEEN 0 AND 100),
    raw_score      REAL NOT NULL,
    PRIMARY KEY (run_id, finding_id)
);

CREATE TABLE finding_evidence (
    run_id     TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    event_id   TEXT NOT NULL,
    position   INTEGER NOT NULL,
    PRIMARY KEY (run_id, finding_id, event_id),
    FOREIGN KEY (run_id, finding_id) REFERENCES findings(run_id, finding_id)
        ON DELETE CASCADE
);

CREATE TABLE contributions (
    run_id     TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    name       TEXT NOT NULL,
    value      REAL NOT NULL,
    weight     REAL NOT NULL,
    inputs     TEXT NOT NULL,
    reason     TEXT NOT NULL,
    PRIMARY KEY (run_id, finding_id, name),
    FOREIGN KEY (run_id, finding_id) REFERENCES findings(run_id, finding_id)
        ON DELETE CASCADE
);

CREATE TABLE plugin_runs (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    plugin      TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('ok','failed','skipped')),
    duration_ms INTEGER NOT NULL DEFAULT 0,
    findings    INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    PRIMARY KEY (run_id, plugin)
);

-- Taban çizgisi: Welford birikimli istatistik (EK-2 için)
CREATE TABLE baselines (
    scope TEXT NOT NULL,          -- 'actor_asset' | 'asset' | 'actor'
    key   TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    n     INTEGER NOT NULL,
    mean  REAL NOT NULL,
    m2    REAL NOT NULL,
    PRIMARY KEY (scope, key, rule_id)
);

CREATE TABLE schema_version (version INTEGER NOT NULL);
```

**Tekrar kontrolü (FR-5.3).** `runs.fingerprint` üzerinde `UNIQUE` kısıtı var.
Aynı parmak izli ikinci çalıştırma yeni satır açmaz; var olan `run_id` döner ve
bulgular `INSERT OR REPLACE` ile aynı anahtarlara yazılır. Sonuç: tekrar
çalıştırmada kayıt sayısı sabit kalır.

---

## 5. Veri akışı

```mermaid
sequenceDiagram
    participant C as İstemci
    participant A as API
    participant Q as JobQueue
    participant E as AnalysisEngine
    participant D as DataCollector
    participant P as Plugins
    participant R as Correlation+Risk
    participant S as SqliteRepository

    C->>A: POST /api/v1/analyses
    A->>S: run kaydı (status=queued)
    A->>Q: işi kuyruğa al
    A-->>C: 202 {run_id, status:queued}
    Q->>E: çalıştır(run_id)
    E->>S: status=running
    E->>D: oku + doğrula + normalleştir + tekilleştir
    D-->>E: geçerli olaylar, tekrarlar, reddedilenler
    E->>S: olayları ve reddedilenleri yaz
    E->>P: her eklentiyi izole çalıştır
    P-->>E: bulgular (+ hatalı eklenti işaretlenir)
    E->>R: olay grafiği → incident → katkı bazlı puan
    R-->>E: puanlanmış bulgular
    E->>S: incident, finding, evidence, contribution yaz
    E->>S: status=completed + sayımlar + parmak izi
    C->>A: GET /api/v1/analyses/{run_id}/findings
    A->>S: sorgula
    A-->>C: 200 bulgular + gerekçeler
```

**Hata yolu.** Eklenti hatası akışı durdurmaz (`plugin_runs.status='failed'`).
Geçersiz veri akışı durdurmaz (`rejected_records`). Yalnızca kaynak okunamazsa
veya depolama hata verirse çalıştırma `failed` olur ve `error_code` yazılır.

---

## 6. Korelasyon algoritması (EK-1)

### 6.1 Neden grafik, neden tek boyutlu gruplama değil

`groupby(actor, asset)` tek bir ilişki boyutu görür. Oysa:

- **Yatay hareket:** aynı `actor`, **farklı** `asset_id` → aktöre göre gruplayınca
  tek bulgu gibi görünür, varlığa göre gruplayınca iki ayrı bulguya bölünür.
  İkisi de yanlış.
- **Parola püskürtme:** aynı `asset_id`, **farklı** `actor` → aktöre göre
  gruplayınca her aktör eşiğin altında kalır ve hiçbir şey görünmez.

Grafik her iki kenar tipini aynı anda taşıdığı için bu iki örüntü de tek yapıda
çıkar.

### 6.2 Kuruluş

- **Düğüm:** doğrulanmış olay.
- **Aktör kenarı:** `|t_i − t_j| ≤ W` **ve** `actor_i = actor_j`.
- **Varlık kenarı:** `|t_i − t_j| ≤ W` **ve** `asset_i = asset_j` **ve** iki olay
  da `recon_access` aşamasında (başarısız giriş). Bkz. ADR-9.
- **Bileşen:** birleştirme-bulma (union-find) ile bağlı bileşenler → `Incident`.

### ADR-9 — Varlık kenarları yalnızca başarısız girişler arasında

**Problem.** İlk tasarımda aynı varlığı paylaşan **her** olay çifti pencere
içindeyse bağlanıyordu. 7 satırlık örnekte ve senaryo kütüphanesinde sorun
görünmedi. 100 bin olaylık benchmark'ta ise yoğun bir sunucuda birkaç saniyede
bir mutlaka başka bir olay olduğu için bütün ortam **tek bir 91.415 olaylık
incident'a** zincirlendi. Her bulgu o incident'ın aşama derinliğini miras aldı,
`chain_depth` katkısı her bulguda +20 oldu ve 606 bulgudan 370'i `high` çıktı.

**Karar.** Varlık üzerinden aktörler arası bağa yalnızca bir örüntünün ihtiyacı
var: parola püskürtme, yani başarısız girişler. Yatay hareket ve ele geçirme
zinciri aynı aktörün olayları; aktör kenarı onları zaten bağlıyor.

**Sonuç.** En büyük incident 91.415 → 64-95 olay (5 farklı tohum).

**Bedel.** Aynı makinede farklı aktörlerin başarılı oturumları artık
ilişkilendirilmiyor. Örneğin iki ayrı hesabın aynı anda aynı makinede
çalışması tek bir incident altında görünmez.


**Karmaşıklık.** Saf kurulum O(n²). Uygulama, olayları `actor` ve `asset_id`
kovalarına ayırıp her kovayı zamana göre sıralar ve kayan pencere içinde
komşuları bağlar: **O(n log n)**. Tam grafik maddileştirilmez; yalnızca
union-find yapısı tutulur.

**Determinizm.** Olaylar `(timestamp, event_id)` ikilisine göre sıralı işlenir ve
bileşen temsilcisi bileşendeki en küçük `event_id` seçilir. Böylece `incident_id`
çalıştırmadan çalıştırmaya değişmez — küme/sözlük yineleme sırası sonuca giremez.

### 6.3 Aşama sınıflandırması

| Aşama | Olay tipleri (konfigden) |
|---|---|
| `recon_access` | `login_failed` |
| `access` | `login_success` |
| `post_access` | `file_changed`, `error`, `privilege_change` |

### 6.4 Örüntüler

| Kod | Örüntü | Koşul | Kaynak |
|---|---|---|---|
| P-1 | Başarısız giriş yığılması | aynı actor+asset, ≤5 dk içinde ≥3 `login_failed` | **rehberin asgari kuralı** — `failed_login_threshold` eklentisi |
| P-2 | Yatay hareket | aynı actor, **10 dk içinde ≥3 farklı ve bu aktör için nadir** asset'e `access` (ADR-10) | EK-1 |
| P-3 | Parola püskürtme | aynı asset, ≥N farklı actor `login_failed` | EK-1 |
| P-4 | Başarılı ele geçirme zinciri | aynı actor: `recon_access`+ → `access` → `post_access`, zaman sıralı | EK-1 |
| P-7 | Filo çapında püskürtme | pencere içinde ≥8 farklı actor, ≥2 asset `login_failed`; paylaşılan terminal bastırması | EK-7 |
| P-8 | Hesap üzerindeki toplam baskı | aynı actor, 2 saatte ≥15 `login_failed`, ≥2 asset; tek asset P-6'ya yetiyorsa P-6'ya bırakılır | EK-20, `account_pressure` eklentisi |
| P-9 | Yavaş püskürtme | aynı asset, 2 saatte başarısız olup 5 dk içinde de giremeyen ≥12 farklı actor; P-3'e yetecek kadar hızlıysa P-3'e bırakılır | EK-20, `slow_spray` eklentisi |

P-1 asgari işlev olduğu için **eklenti olarak** gerçeklenir
(`failed_login_threshold`), korelatör içinde değil: aksi halde aynı kural iki
yerde üretilir ve ikisinden biri sessizce bayatlardı. Korelatör yalnızca grafiğe
ihtiyaç duyan örüntüleri (P-2, P-3, P-4) üretir.

### ADR-10 — Yatay hareket "yenilik" ile tanımlanır

**Problem.** P-2'nin ilk hali analiz edilen tüm verideki farklı varlıkları
sayıyordu. Gerçekçi bir günde neredeyse her kullanıcı alışık olduğu 2-3 makineye
giriyor; benchmark **598 yanlış alarm** verdi. Kurala zaman penceresi eklemek
yetmedi, sonuç **1.461** oldu: yoğun kullanıcılar alışık oldukları makineler
arasında dakikalar içinde gidip geliyor.

**Karar.** Yatay hareketi ayıran şey hız ya da genişlik değil, **yenilik**.
Saldırgan makinelere birer kez ulaşır; kullanıcı aynı makinelere onlarca kez
döner. Bir varlık ancak bu aktörün analiz edilen veride ona en fazla 2 kez
eriştiği durumda sayılır; kural, 10 dakika içinde bu türden ≥3 varlığa
ulaşıldığında tetiklenir. Yenilik girdinin kendisinden hesaplanır, dolayısıyla
kural verisinin saf fonksiyonu olarak kalır (saklanan bir geçmiş yok).

**Sonuç.** P-2 yanlış alarmları 598 → 0. Gömülü saldırgan (20 tohumla yeniden ölçüldü) her tohumda da
yakalandı.

**Bilinen kör nokta.** Ele geçirilmiş bir hesap yeni makinelerde **yoğun**
kullanılırsa o makineler alışılmış görünür. Bunu kapatmak için çalıştırmalar
arası "ilk kez görülme" geçmişi gerekir; o da varsayılan olarak kapalı olan
taban çizgisi deposuna bağlı (ADR-7).

İkinci eklenti `post_access_activity` (**P-5**) erişim sonrası etkinlik
yığılmasını yakalar: aynı actor+asset için pencere içinde ≥3 `file_changed` /
`privilege_change` / `error` olayı **ve** en az biri şiddet ≥3. P-4'ten farkı,
önceden başarısız giriş aramamasıdır — geçerli kimlik bilgisiyle giren bir aktör
P-4'ü tetiklemez ama P-5'i tetikler.

---

## 7. Risk algoritması (EK-2)

### 7.1 Katkılar

Bulgu `F`, kanıt olayları `E` (|E| = n), kural eşiği `thr`, referans zaman `T₀`.

| # | Katkı | Formül | İşaret | Neden |
|---|---|---|---|---|
| 1 | `severity_base` | `w₁ · max(sev)/4` | + | En kötü olay tabanı belirler |
| 1b | `rule_prior` | `min(w, prior[rule_id])` (konfigden, 0-25) | + | Örüntünün kendisinin ciddiyeti; bkz. ADR-11 |
| 2 | `volume` | `w₂ · min(1, ln(1+n/thr) / ln(1+V))` | + | 3→6 artışı 300→600'den anlamlı; logaritmik |
| 3 | `velocity` | `w₃ · min(1, rate/R)`, `rate = n/max(span_dk,1)` | + | 10 saniyede 3 deneme ≠ 5 dakikada 3 deneme (otomasyon) |
| 4 | `asset_criticality` | `w₄ · (crit(asset) − 0.5) · 2` | ± | Tanımsız varlık nötr (Q-4) |
| 5 | `chain_depth` | `w₅ · (stage_sayısı − 1)/(S_max − 1)` | + | Çok aşamalı olay gerçek ihlal işareti |
| 6 | `baseline_deviation` | `w₆ · tanh(z/3)`, `z = (n − μ)/max(σ,1)` | ± | Hiç başarısız giriş görmeyen sunucudaki 5 deneme, kiosk'taki 5 denemeden ağır |
| 7 | `recency_decay` | `−w₇ · (1 − e^(−Δt/H))` | − | Eski bulgu önceliği düşer; `Δt = T₀ − ended_at` |

Taban çizgisi yoksa 6. katkı 0'dır ve gerekçesi *"taban çizgisi yok"* yazar —
sessizce sıfır değil, **açıkça** sıfır.

### ADR-11 — Örüntü önceliği (sekizinci katkı)

**Problem.** Model kurala kördü. Olay şiddeti kaynak tarafından olay başına
atanıyor ve başarılı giriş her yerde şiddet 1. Benchmark'ta gerçek saldırganın
yatay hareket bulgusu **27,88 puanla en sona** düştü; şifresini üç kez yanlış
giren sıradan bir kullanıcı (51,88) bile üstündeydi.

**Karar.** Kural başına yapılandırılmış bir `rule_prior` katkısı (0-25):
P-1 0, P-5 5, P-3 10, P-6 10, P-7 15, P-8 15, P-9 15, P-2 20, P-4 25. P-1 sözleşme kuralı
olduğu için 0'da kaldı; bu sayede yayımlanan çalışılmış örnek (55,46) değişmedi.

**Sonuç.** Yatay hareket 27,88 → 53,76. Tam ele geçirme zinciri 73,04 → 84,53
(`critical`). 20 tohumun 16'sında her gerçek saldırı her yanlış alarmın üstünde.

**Bilinçli olarak durulan yer.** Tohum 2'de, eşiğin tam sınırında (5 aktör)
kalan ve bastırılamayan bir yanlış P-3 iki gerçek saldırının üstüne çıktı. Bunu
düzeltmek için öncelikleri daha fazla oynatmak mümkündü; yapılmadı. Bu noktadan
sonrası, kendi ürettiğimiz veriye göre ince ayar olurdu. Ölçüm olduğu gibi
raporlandı (TEST_REPORT bölüm 9).

### 7.2 Sınırlama: doygunluk

```
S = max(0, Σ cᵢ)
score = 100 · (1 − e^(−S/τ))
```

| Özellik | Sonuç | Doğrulama |
|---|---|---|
| `S` içinde monoton artan | Sıralama her zaman korunur | `scripts/risk_scale_check.py` |
| `0 ≤ score ≤ 100` | Aralık şartı sağlanır | aynı betik |
| Pratik tavan bastırılmıyor | Mevcut kural setinin pozitif katkı bütçesi `S_max = 125` (ADR-11 ile 100'den); bu da `93.78` puana karşılık gelir | aynı betik |

**Düzeltme (2026-12-21).** Bu bölümün ilk taslağında "fonksiyon asimptotiktir,
hiçbir zaman 100'e ulaşmaz, dolayısıyla farklı iki `S` asla aynı puana oturmaz"
yazıyordu. Betik çalıştırılınca bu iddianın **float64'te yanlış** olduğu görüldü:
`τ = 45` için puan `S ≈ 1685` değerinden itibaren tam olarak `100.0` oluyor.
İddia matematikte doğru, kayan noktada değil. Doğru ifade şudur:

> Sıralama, `S < 1685` aralığında korunur. Mevcut kural setinin pozitif katkı
> bütçesi `S_max = 125` olduğu için bu sınır gerçekçi hiçbir bulgu tarafından
> zorlanmaz; ileride eklenecek katkılar bütçeyi 1685'in üzerine çıkarırsa `τ`
> yeniden ayarlanmalıdır.

Kayıt: `AI_USAGE_LOG.md` AIL-005.

**`τ = 45` seçimi.** İlk bütçede `S_max = 100` → `89.16` puan idi ve üstteki
~11 puanlık boşluk, yeni bir katkı eklendiğinde ölçeğin yeniden ayarlanması
gerekmesin diye bilinçli bırakılmıştı. ADR-11'deki örüntü önceliği tam olarak bu
boşluğu kullandı: `S_max = 125` → `93.78`, τ değişmeden. Alternatif `τ = 60` denendi; `S_max` puanı `81.1`
çıktığı için `critical` eşiği (80) neredeyse erişilemez hale geliyordu.

**ADR-2 — Karar: klipleme yerine doygunluk.**
`min(S, 100)` ile 10 başarısız giriş de 500 başarısız giriş de 100 puan alır ve
analistin öncelik sırası yok olur. Bu, projenin tasarım tezine doğrudan aykırı.
Doygunluk aynı aralığı sıralamayı kaybetmeden verir.
*Bedel:* yüksek uçta çözünürlük azalır (90 ile 95 arasındaki fark küçük `S`
farkına karşılık gelmez). Bu bilinçli: üst uçta ayrım zaten operasyonel olarak
anlamsız, önemli olan 40 ile 70 arasının ayrışması.

### 7.3 Determinizm (NFR-2)

- Referans zaman `T₀` veriden türetilir (en geç olay zamanı) veya `--now` ile verilir.
  **Duvar saati puanlamaya girmez.**
- Katkı üretimi saf fonksiyondur: `score(events, config, T₀)`.
- Kayan nokta toplama sırası sabittir (katkılar sabit sırada toplanır).
- Raporda 2 ondalığa yuvarlanır; sıralama için tam hassasiyet veritabanında tutulur.

### 7.3.1 ADR-7 — Taban çizgisi öğrenmesi varsayılan olarak kapalı

**Problem.** `baseline_deviation` katkısı veritabanındaki öğrenilmiş durumu
okur. Öğrenme açıkken birinci çalıştırma taban çizgisini yazar, ikinci
çalıştırma onu okur — yani **aynı veri ve aynı ayarla farklı puan** çıkar.
Bu, NFR-1 (tekrarlanabilirlik) ve AC-6 (tekrar çalıştırma) ile doğrudan çelişir.
Bu çelişki uygulama sırasında, iki kez çalıştırma testi yazılırken ortaya çıktı;
tasarım aşamasında gözden kaçmıştı.

**Reddedilen çözüm.** "Taban çizgisini parmak izinin dışında tut, nasılsa
küçük bir fark." Reddedildi: puanın açıklanamayan biçimde değişmesi, projenin
tasarım tezinin tam tersi.

**Karar.**
1. `risk.baseline.enabled` varsayılan `false`. Kapalıyken katkı **ilan edilmiş
   sıfırdır** — gerekçesi "taban çizgisi yok" yazar, sessizce atlanmaz. Çalıştırma
   girdilerinin saf fonksiyonudur.
2. Açıkken, taban çizgisi tablosunun özeti (`baseline_state`) parmak izinin
   **beşinci bileşeni** olur. Öğrenmeden sonraki bir çalıştırma farklı parmak
   izine sahip olur; yani "aynı çalıştırmanın tekrarı" değil, dürüstçe **yeni bir
   çalıştırma** sayılır ve `runs diff` farkın kaynağını `baseline_state` olarak
   gösterir.

**Bedel.** Taban çizgisi özelliği varsayılan akışta devre dışı; değer üretmesi
için kullanıcının bilinçli olarak açması gerekiyor. Bu bedel kabul edildi,
çünkü sessizce değişen bir puan, hiç olmayan bir özellikten daha zararlı.

**Kanıt.** `tests/e2e/test_acceptance.py::test_acceptance_rerun_idempotent`
aynı dosyayı iki kez ve aynı veriyi JSON biçiminde bir kez çalıştırır; üç
çalıştırma da aynı `run_id`, aynı parmak izi ve aynı puanı üretir, tablolardaki
kayıt sayısı değişmez.

### 7.4 Çalışılmış örnek — rehberin E01-E03 senaryosu

Girdi: 3 × `login_failed`, `severity = 2`, `actor = u1`, `asset = LAB-01`
(kritiklik 0.8), zaman aralığı 10:00-10:02 (span 2 dk), eşik 3.
Incident E04 (`login_success`) ile birleştiği için aşama sayısı 2.
Taban çizgisi yok. Referans zaman = 11:00 (en geç olay, E05); en yeni kanıt
E03 10:02 olduğu için yaş **58 dakika**.

| Katkı | Değer | Gerekçe |
|---|---:|---|
| `severity_base` | +12.50 | En yüksek şiddet 2/4 |
| `rule_prior` | +0.00 | P-1 sözleşme kuralı, öncelik yok |
| `volume` | +5.78 | 3 olay, eşik 3 — eşiğin tam üstünde |
| `velocity` | +2.25 | 1.50 olay/dk — otomasyon referansının (10/dk) altında |
| `asset_criticality` | +6.00 | LAB-01 kritikliği 0.80 (nötrün üstünde) |
| `chain_depth` | +10.00 | 3 aşamanın 2'si: başarısız girişler + başarılı giriş |
| `baseline_deviation` | +0.00 | Bu actor+asset için taban çizgisi yok |
| `recency_decay` | −0.13 | Kanıt 0.97 saat eski (yarı ömür 72 saat) |
| **S (toplam)** | **+36.397935** | |
| **Puan** | **55.46** | `100 · (1 − e^(−36.397935/45))` → seviye `medium` |

Bu sayılar iki bağımsız yoldan üretilir ve eşleşmek zorundadır:
`python scripts/risk_scale_check.py` (formüllerin elle kodlanmış hali) ve
`ExplainableRiskModel` (üretim kodu). İlk taslakta yaş 1 saat varsayılmış ve
`recency_decay` −0.14 yazılmıştı; üretim kodu çalıştırılınca gerçek yaşın 58
dakika olduğu görüldü ve tablo düzeltildi.
Faz 03'te aynı senaryo `tests/e2e/test_acceptance.py::test_acceptance_risk`
içinde sabitlenecek.

**Neden `medium` doğru sonuç:** Üç başarısız giriş ve ardından başarılı giriş,
parolasını hatırlamakta zorlanan bir kullanıcıyla da açıklanabilir. `high`
vermek yanlış pozitif maliyetini yükseltirdi. Aynı aktör ikinci bir varlıkta
görünürse P-2 (yatay hareket) ayrı ve daha yüksek puanlı bir bulgu üretir.

### 7.5 Seviye eşikleri (konfigden)

| Puan | Seviye |
|---|---|
| < 20 | `info` |
| 20-39 | `low` |
| 40-59 | `medium` |
| 60-79 | `high` |
| ≥ 80 | `critical` |

---

## 8. Eklenti arayüzü

```python
class AnalysisPlugin(Protocol):
    plugin_id: str
    rule_ids: tuple[str, ...]
    version: str

    def configure(self, settings: Mapping[str, object]) -> None: ...

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]: ...
```

**Sözleşme (uyum testleriyle zorlanır, EK-5):**

1. **Determinizm** — aynı girdi, aynı çıktı (sıra dahil).
2. **Saflık** — girdi dizisini veya `Event` nesnelerini değiştirmez (tipler `frozen`).
3. **Kanıt** — her `Finding`, yalnızca girdideki `event_id`'leri taşır.
4. **Boş girdi** — boş dizi için boş sonuç, istisna değil.
5. **İzolasyon** — eklenti istisnası çağıranı çökertmez; `PluginManager` yakalar,
   `plugin_runs` tablosuna `failed` yazar.
6. **Çekirdek bağımsızlığı** — eklenti yalnızca `domain` ve `ports` import eder.

**Keşif.** `plugins/` altındaki modüller taranır ve `phantom_core.plugins` giriş
noktası grubu okunur; etkin eklentiler `config/default.yaml` içindeki listeden
seçilir. Yeni eklenti eklemek = bir dosya + bir konfig satırı. Çekirdekte
değişiklik yok (US-06).

---

## 9. REST API taslağı

Taban yol: `/api/v1`

| Yöntem | Uç | Yanıt |
|---|---|---|
| `POST` | `/analyses` | `202` `{run_id, status}` |
| `GET` | `/analyses/{run_id}` | `200` durum + sayımlar + parmak izi |
| `GET` | `/analyses/{run_id}/findings` | `200` bulgular (`min_score`, `level` filtreleri) |
| `GET` | `/analyses/{run_id}/incidents` | `200` olay zincirleri |
| `GET` | `/analyses/{run_id}/report?format=json\|csv` | `200` rapor |
| `GET` | `/runs` | `200` çalıştırma geçmişi |
| `GET` | `/runs/diff?a=&b=` | `200` fark + farkın kaynağı (EK-3) |
| `GET` | `/health` | `200` `{status, schema_version, code_version}` |
| `GET` | `/sources` | `200` izinli dizinlerdeki olay dosyaları |
| `GET` | `/dashboard` | Web paneli (bkz. 13.1) |

### 9.1 İstek örneği

```json
POST /api/v1/analyses
{
  "source": { "type": "csv", "path": "data/samples/acceptance.csv" },
  "config_overrides": { "correlation.window_seconds": 300 }
}
```

### 9.2 Hata sözleşmesi (FR-7.6)

```json
{ "error_code": "VALIDATION_ERROR", "message": "...", "details": {...}, "run_id": null }
```

| `error_code` | HTTP | Anlam |
|---|---|---|
| `VALIDATION_ERROR` | 400 | İstek gövdesi sözleşmeye uymuyor |
| `HOST_NOT_ALLOWED` | 400 | Host başlığı `api.allowed_hosts` içinde değil (DNS rebinding) |
| `OVERRIDE_NOT_ALLOWED` | 400 | `config_overrides` izinli listede olmayan bir ayarı ya da aralık dışı bir değeri istiyor |
| `RUN_NOT_FOUND` | 404 | `run_id` yok |
| `UNSUPPORTED_FORMAT` | 415 | `source.type` desteklenmiyor |
| `SOURCE_UNREADABLE` | 422 | Dosya okunamadı veya ayrıştırılamadı |
| `SOURCE_FORBIDDEN` | 403 | Yol izinli dizinlerin dışında (ADR-8) |
| `STORAGE_ERROR` | 503 | Veritabanı erişilemez |
| `INTERNAL_ERROR` | 500 | Beklenmeyen hata (log'da `run_id` ile izlenir) |

**Eklenti hatası HTTP hatası değildir.** Analiz tamamlanır; hatalı eklenti
rapor gövdesinde `plugin_runs` altında `failed` olarak görünür. Gerekçe:
tek bir kuralın çökmesi, diğer kuralların bulgularını görünmez yapmamalı.

---

## 10. Asenkron çalışma

**ADR-3 — Karar: süreç içi `asyncio` iş kuyruğu.**

*Alternatif:* Celery + Redis.
*Red gerekçesi:* Harici broker, NFR-4 (3 komutla kurulum) ve CI'da servis
bağımsızlığı şartlarını bozar; dağıtık çalışma kapsam dışı.
*Karar:* `asyncio.Queue` + sınırlı sayıda işçi görev. İş durumu **veritabanında**
tutulur, bellekte değil — süreç yeniden başlasa da `queued`/`running` işler
görünür kalır ve açılışta `running` durumunda kalmış işler `failed` olarak
işaretlenir (orphan recovery).
*Bedel:* tek süreç sınırı. Gereksinim "bloklamamak" olduğu için yeterli;
ölçekleme gerekirse `JobQueue` portu arkasında Celery adaptörü eklenir.

---

## 11. Çalıştırma parmak izi (EK-3)

```
fingerprint = sha256(
    data_hash | config_hash | ruleset_version | code_version | baseline_state
)
```

| Bileşen | Kaynak |
|---|---|
| `data_hash` | Normalleştirilmiş olayların kanonik serileştirmesinin hash'i (dosya adı ve satır sırası dahil değil) |
| `config_hash` | Etkin konfigürasyonun kanonik JSON hash'i |
| `ruleset_version` | Etkin eklentilerin `plugin_id@version` listesi |
| `code_version` | Paket sürümü + varsa git commit |
| `baseline_state` | Öğrenilmiş taban çizgisi tablosunun özeti; öğrenme kapalıyken sabit `disabled` (ADR-7) |

`data_hash` dosya adından ve satır sırasından bağımsızdır: aynı olay kümesi
farklı sırada verilse de aynı hash çıkar. Böylece "aynı veri" iddiası biçimsel
olarak tanımlı hale gelir.

`runs diff A B` çıktısı: eklenen / kaybolan / puanı değişen bulgular **ve**
hangi parmak izi bileşeninin farklı olduğu. Böylece "puan neden değişti?"
sorusunun cevabı tahmin değil, kayıt olur.

---

## 12. Konfigürasyon

Tek doğruluk kaynağı [`config/default.yaml`](config/default.yaml). Aşağıdaki alıntı o dosyadan alındı ve
`tests/unit/test_docs_match_behaviour.py` her değerin dosyadakiyle aynı olduğunu kontrol ediyor;
yani bu blok bayatlarsa CI kırılır.

```yaml
# config/default.yaml (alıntı)
correlation:
  window_seconds: 300
  failed_login_threshold: 3
  spray_distinct_actors: 5
  spray_fleet_distinct_actors: 8
  spray_fleet_distinct_assets: 2
  spray_benign_success_ratio: 0.6
  lateral_distinct_assets: 3
  lateral_window_seconds: 600
  lateral_rare_max_accesses: 2
  sustained_window_seconds: 7200
  sustained_threshold: 15
  slow_spray_distinct_actors: 12
  stages:
    recon_access: [login_failed]
    access: [login_success]
    post_access: [file_changed, error, privilege_change]
risk:
  tau: 45.0
  volume_reference: 10
  rate_reference_per_min: 10.0
  recency_half_life_hours: 72
  max_stages: 3
  rule_priors: {P-1: 0, P-2: 20, P-3: 10, P-4: 25, P-5: 5, P-6: 10, P-7: 15, P-8: 15, P-9: 15}
  weights: {severity_base: 25.0, rule_prior: 25.0, volume: 20.0, velocity: 15.0, asset_criticality: 10.0,
    chain_depth: 20.0, baseline_deviation: 10.0, recency_decay: 10.0}
  levels: {low: 20, medium: 40, high: 60, critical: 80}
plugins:
  enabled: [failed_login_threshold, post_access_activity, sustained_pressure, account_pressure, slow_spray]
api:
  allowed_source_dirs: [data]
```

Hiçbir eşik kodda sabit değildir (FR-3.5). Konfigürasyon `config_hash` üzerinden
parmak izine girer; ayar değişikliği sonucu değiştirir ve bu değişiklik
izlenebilir olur.

---

## 13. Bağımlılık sınırlarının testle zorlanması

`tests/unit/test_dependency_boundaries.py`:

1. `phantom_core.domain` import grafiğinde yalnızca stdlib bulunur.
2. `phantom_core.core` ve `phantom_core.correlate`, `phantom_core.risk`
   grafiklerinde `persist`, `api`, `report` **bulunmaz**.
3. Her etkin eklentinin import grafiği `domain` ve `ports` dışına çıkmaz.

Bu üç test, ADR-1'in gerekçesini iddia olmaktan çıkarıp kanıta çevirir.

---

## 13.1 Web paneli (v0.5.0)

Panel, API'nin yanında duran **bir adaptör daha**: çekirdeğe dokunmaz, yalnızca
REST uçlarını çağırır. Ayrı bir derleme adımı, çerçeve ya da CDN yok; üç statik
dosya (`api/static/index.html`, `app.js`, `style.css`) pakete gömülü ve FastAPI
tarafından servis ediliyor.

| Ekran | Kaynak uç |
|---|---|
| Çalıştırma listesi ve sayımlar | `GET /runs` |
| Kayıt / geçerli / tekrar / hatalı kartları | `GET /analyses/{id}/report?format=json` |
| Bulgular tablosu (puana göre sıralı) | `GET /analyses/{id}/findings` |
| **Puanın gerekçesi** — 8 katkının imzalı çubuk grafiği | aynı uç, `contributions` alanı |
| Olay zincirleri ve aşamaları | `GET /analyses/{id}/incidents` |
| İki çalıştırmanın farkı ve **farkın kaynağı** | `GET /runs/diff` |
| Yeni analiz için dosya seçici | `GET /sources` |

Panelin varlık sebebi tasarım tezinin görünür hali: katkı çubukları sıfır
ekseninin iki yanına çiziliyor, yani `recency_decay` gibi negatif bir katkı puanı
gözle görülür biçimde **aşağı** çekiyor.

### ADR-8 — Kaynak dosya izin listesi

**Problem.** v0.4.0'a kadar API, istekte adı geçen herhangi bir yolu okuyordu.
Komut satırından kullanılan yerel bir servis için kabul edilebilirdi ve
SECURITY.md bunu sınırlama olarak yazıyordu. Panel eklenince durum değişti:
tarayıcıda açık herhangi bir sayfa artık analiz formunu tetikleyebilir.

**Reddedilen seçenek.** "Panel zaten yerel, sorun yok." Reddedildi: yerel
olmak, tarayıcı üzerinden tetiklenebilir olmamak anlamına gelmiyor.

**Karar.** `api.allowed_source_dirs` (varsayılan `data`). Yol önce
`Path.resolve()` ile çözülüyor, sonra izinli köklerden birinin altında mı diye
bakılıyor; `../` ve dışarı işaret eden sembolik bağlar böylece yakalanıyor.
Dışarıdaki yol `SOURCE_FORBIDDEN` (403), izinli dizindeki olmayan dosya
`SOURCE_UNREADABLE` (422) — "yasak" ile "yok" ayrı şeyler.

**Bedel.** Analiz edilecek dosyanın önce izinli bir dizine konması gerekiyor.

## 13.2 Ham log adaptörü (v0.7.0)

Rehberin paylaştığı tek veri bağlantısı AIT Log Data Set; oradaki sunucular düz
syslog `auth.log` yazıyor. Bu biçim yedi alanlı sözleşmede değil. İki yol vardı:
çekirdeğe yeni bir biçim öğretmek ya da biçimi kenarda sözleşmeye çevirmek.
Birincisi ADR-1'i bozar. Adaptör ikincisini yapar ve ürettiği kayıtlar CSV/JSON
ile **aynı** `DataCollector` doğrulamasından geçer; yani adaptör hatalı bir kayıt
üretse bile çekirdeğe giremez, gerekçesiyle reddedilir.

```mermaid
flowchart LR
    L[auth.log] --> A[SshdAuthLogSource] -->|RawRecord| C[DataCollector] --> E[AnalysisEngine]
    F[CSV / JSON] --> R[readers] -->|RawRecord| C
```

| Satır | `event_type` | `severity` |
|---|---|---|
| `Failed password for <user>` | `login_failed` | 2 |
| `Failed password for invalid user <user>` | `login_failed` | 3 |
| `Accepted ... for <user>` | `login_success` | 1 |
| `sudo: <user> : ... COMMAND=` | `privilege_change` | 3 |

`Invalid user`, `pam_unix`, `Connection closed` gibi satırlar bilerek atlanır:
her biri yukarıdakilerden birinin tekrarıdır ve sayılsa her başarısızlık iki kez
sayılırdı. `event_id`, satırın SHA-256 özetinden türer; aynı dosya iki kez
okunursa aynı kimlikler çıkar ve parmak izi değişmez (NFR-2).

**Sözleşme sınırı.** Kaynak IP okunur ama konacak alan yoktur. `actor` sözleşmede
hesap adıdır; IP tabanlı analiz bir sözleşme genişletmesi gerektirir.

### ADR-12 — Yılı ve saat dilimi olmayan damga tahmin edilmez

**Bağlam.** RFC 3164 damgası (`Dec 31 23:58:10`) ne yıl ne saat dilimi taşır.

**Seçenekler.** (a) İçinde bulunulan yılı ve makinenin yerel dilimini varsaymak;
(b) dosyanın değiştirilme zamanından çıkarmak; (c) ikisini de açıkça istemek.

**Karar.** (c). Verilmezse her satır `__parse_error__` ile ve nasıl düzeltileceğini
söyleyen bir mesajla reddedilir. Aralık → ocak geçişi dosya içinde yılı ilerletir.

**Gerekçe.** (a) ve (b), sonucu analizin çalıştırıldığı makineye ve güne bağlar:
aynı dosya iki makinede iki farklı parmak izi verir (ADR-6 ile çelişir). Yanlış
dilim her korelasyon penceresini saatlerce kaydırır. Bu, toplayıcının zaman
dilimsiz ISO damgalarını reddetme gerekçesiyle aynıdır; adaptör aynı kuralı
uygular.

---

## 13.3 API anahtarları ve roller (v0.8.0)

### ADR-13 — Anahtar, rol ve varsayılan

**Bağlam.** Rehber RBAC'ı isteğe bağlı ek olarak öneriyor. Daha önemlisi:
kimlik doğrulaması olmayan bir API ağa açıldığında, ona ulaşan herkes analiz
başlatır ve her sonucu okur. Host izin listesi bunu engellemez; yalnızca
tarayıcı üzerinden gelen DNS rebinding'i keser.

**Seçenekler.** (a) Kullanıcı hesapları ve parola; (b) imzalı JWT; (c) sunucuda
saklanan, iptal edilebilir API anahtarları.

**Karar.** (c), üç rolle. Roller birbirinin üst kümesi:

| Rol | İzin |
|---|---|
| viewer | Okuma uçları |
| analyst | + `POST /api/v1/analyses`, `POST …/decisions`; yeni yazma uçları da varsayılan olarak bu rolü ister |
| admin | + `config_overrides` |

```mermaid
flowchart LR
    R[istek] --> H{Host izinli mi?} -->|hayır| E1[400 HOST_NOT_ALLOWED]
    H -->|evet| P{açık yol mu?} -->|evet| OK[uç]
    P -->|hayır| L{bu adres kilitli mi?} -->|evet| E2[429]
    L -->|hayır| K{anahtar geçerli mi?} -->|hayır| E3[401 AUTH_REQUIRED]
    K -->|evet| G{rol yetiyor mu?} -->|hayır| E4[403 ROLE_FORBIDDEN]
    G -->|evet| OK
```

**Gerekçe.**
- (a) hesap, parola sıfırlama ve oturum yönetimi demek; kapsam dışı ve bu
  proje için saldırı yüzeyini büyütür. (b) bir kez verilen JWT süresi dolana
  kadar iptal edilemez; anahtar ise `keys revoke` ile bir sonraki istekte ölür.
- `config_overrides` admin'de, çünkü puanın anlamını değiştirir.
- Anahtar yönetimi API'de yok: çalınan bir anahtar yeni anahtar üretemez.
- Anahtar biçimi `pck_<id>_<sır>`. Kimlik herkese açık (log ve liste onu
  gösterir), sırrın yalnızca SHA-256'sı saklanır. Tuzlu yavaş özet gerekmez:
  sır 256 bit rastgele, insanın seçtiği bir parola değil. Bilinmeyen kimlik ve
  yanlış sır aynı sürede reddedilir.
- Varsayılan kapalı, çünkü rehberin kabul akışı ve tek kişilik yerel kullanım
  anahtarsız çalışmalı. Bu varsayılanın riski `serve` korumasıyla kapatıldı:
  anahtarlar kapalıyken loopback dışına dinlemek reddedilir;
  `--allow-unauthenticated` bunu açık bir tercih yapar. Docker imajı bu bayrakla
  başlar ve portu yalnızca ana makinenin loopback'inde yayınlar.

**Bilinen sınır.** TLS yok; anahtarlar süresiz. Ağa açılırken önüne TLS
sonlandıran bir ters vekil konmalı.

---

## 13.4 AI destekli açıklama (v0.10.0)

### ADR-14 — Yerel, doğrulanmış, puandan bağımsız

**Bağlam.** Rehber "sentetik veri üzerinde AI destekli açıklama" öneriyor ve
aynı rehber gerçek kayıtların AI servislerine yüklenmesini yasaklıyor. Puan
zaten katkılarıyla açıklanıyor; eksik olan, tabloyu okumak istemeyen biri için
tek paragraf.

**Seçenekler.** (a) Bulut LLM API'si; (b) açıklamayı puana katmak (modelin
"ciddi" demesi puanı artırsın); (c) yerel model, çıktı doğrulanır, puana dokunmaz.

**Karar.** (c).

```mermaid
flowchart LR
    F[bulgu] --> X[facts: puan, katkılar, kanıt sayısı, ATT&CK]
    X -->|VERI bloğu| M[yerel model<br/>127.0.0.1 / ::1]
    M --> V{metindeki sayılar ve<br/>kimlikler bulguda var mı?<br/>puan iddiası doğru mu?}
    V -->|evet| OK[doğrulandı]
    V -->|hayır| W[doğrulanamayan kısım işaretlenir]
    M -.erişilemez.-> T[kural tabanlı metin]
```

**Gerekçe.**
- (a) veriyi makineden çıkarır. Adres loopback değilse sunucu başlamaz;
  yönlendirme izlenmez, yani loopback'teki bir sunucu isteği dışarı da aktaramaz.
- (b) puanı deterministik olmaktan çıkarır ve parmak iziyle tekrar üretilemez
  hale getirir. Açıklama ne puanı, ne seviyeyi, ne parmak izini değiştirir;
  `explain` bölümü konfigürasyon özetine bile girmez (AIL-027).
- Model uydurabilir. Bu yüzden çıktı gösterilmeden karşılaştırılır: her sayı ve
  her `P-n` / `Tnnnn` kimliği bulgunun içeriğinde geçmeli, "puan X" iddiası
  gerçek puanla eşleşmeli (AIL-029). Uyuşmayan kısım gizlenmez, işaretlenir.
- Bulgu başlıkları girdi dosyasından gelen adlar taşır; enjeksiyon veriden
  gelebilir. Veri, modele "talimat değil" denen ayrı bir blokta verilir. Bu tek
  başına güvence değildir; asıl güvence dönen metnin doğrulanmasıdır.
- Sıcaklık 0 ve sabit tohum: aynı bulgu, modelin izin verdiği ölçüde aynı metin.

- Puanı en çok yükselten üç katkı modele **hazır sıralı** verilir (v0.17.0). Tam tablo
  verildiğinde gerçek modeller sıklıkla yanlış katkıyı seçti; sıralama modelin işi değil.
- Yanıt uzunluğu sınırlıdır; bir model aynı cümleyi sonsuza dek yineleyebiliyor.

**Bilinen sınır.** Üç gerçek modelle denendi (TEST_REPORT 9.5, AIL-041). Doğrulama cümlenin *doğru* olduğunu değil,
bulguda olmayan bir sayı ya da kimlik içermediğini garanti eder.

---

## 13.5 Analist kararı (v0.11.0)

### ADR-15 — Karar puanın yanında durur, kanıtın içeriğine bağlanır

**Bağlam.** Ölçekli testte 8 bulgunun 2'si yanlış alarmdı. Bunu gören analistin
yazacağı bir yer yoktu; her yeniden çalıştırmada aynı bulguya yeniden bakılıyordu.

**Seçenekler.** (a) Yanlış alarm denen bulgunun puanını düşürmek ya da onu
gizlemek; (b) kararı çalıştırmaya bağlamak; (c) kararı yalnızca `finding_id`'ye
bağlamak; (d) `finding_id` + kanıt olaylarının içerik özeti, puandan ayrı tablo.

**Karar.** (d).

**Gerekçe.**
- (a) puanı girdinin saf fonksiyonu olmaktan çıkarır ve bir kişinin yanılgısını
  herkes için görünmez yapar. Karar puanın yanında gösterilir, içine girmez.
- (b) ayar değişikliğinde ve veri büyüdüğünde kararı kaybeder.
- (c) tehlikeli: `finding_id` kural ve **olay kimliklerinden** türer. Olaylarını
  `E-1, E-2, …` diye numaralayan iki ilgisiz dosyada aynı kimlik çıkabilir ve bir
  "yanlış alarm" gerçek bir saldırıya yapışır. Test bu çakışmayı gerçekten üretir.
- Özet, kanıt olaylarının bütün alanlarını kapsar. Kanıtı aynı kalan bulgu
  kararını korur; kanıta tek olay eklenirse karar düşer ve yeniden bakılması gerekir.

**Kayıt.** `decisions` tablosu yalnızca eklenir; fikir değiştirmek yeni satırdır.
`runs`'a yabancı anahtarı bilerek yok: bulgular her çalıştırmada silinip yazılır,
kararlar silinmez. Karar verenin adı anahtardan alınır.

**Bilinen sınır.** `triage summary` analistin gördüğü isabettir, gerçek etiket
değil: yalnızca bakılan bulguları sayar ve kaçırılan saldırıları göremez.
Raporlar (JSON, CSV, PDF) kararı taşımaz; aynı çalıştırmanın aynı baytları
üretmesi korunur.

---

## 13.6 Eşik duyarlılığı (v0.13.0)

### ADR-16 — Eşik sorusu veriyle yanıtlanır, bulgular kanıtla eşleştirilir

**Bağlam.** O sürümde on bir tespit eşiği vardı ve her biri birinin seçimi. "Neden 3?"
sorusuna elde yalnızca "F1 1.000" cevabı vardı; bu, 4'ün ya da 2'nin ne yapacağını
söylemez.

**Karar.** `core/sensitivity.py` tek ayarı değiştirip aynı olayları yeniden
değerlendirir ve bulgu kümesini bugünkü ayarla karşılaştırır.

- **Eşleştirme `finding_id` ile değil**, aynı kural + en az bir ortak kanıt olayı
  iledir. Kimlik kanıttan türer; pencere genişleyince aynı tespit yeni kimlik alır
  ve kimlikle karşılaştırma bir kayıp ile bir kazanç uydururdu.
- **Hiçbir şey kaydedilmez.** `AnalysisEngine.evaluate` depoya dokunmaz; duyarlılık
  çalışırken yerine her erişimde hata veren bir nesne konur. Varsayımsal
  çalıştırmalar çalıştırma listesini doldurmaz.
- **Çöken eklenti hatadır.** Çöken bir kural bulgu üretmez; bu "bulgu kayboldu"
  diye raporlanamaz.
- **Yalnızca CLI.** Bir istek onlarca analiz demek; API'ye açmak ucuz bir hizmet
  engelleme yolu olurdu.

**Bilinen sınır.** Tek seferde tek ayar değişir; iki eşiğin birlikte etkisi
görünmez. Araç "daha iyi" demez, "farklı" der: etiketsiz veride hangi bulgunun
doğru olduğunu bilemez. Etiketli ölçüm `docs/ESIKLER.md`'dedir.

---

## 13.7 Ön değerlendirme (v0.15.0)

### ADR-17 — P-1 susturulmaz, arada ne olduğu yanına yazılır

**Bağlam.** 20 tohumdaki 63 yanlış alarmın 56'sı P-1. Hepsinde hataların arasında
aynı kişinin aynı makineye başarılı girişi var. Saldırılarda hatalar arka arkaya.

**Seçenekler.** (a) Araya giriş girince P-1'i üretmemek; (b) puanı düşürmek;
(c) bulguya dokunmadan yanına işaret koymak.

**Karar.** (c). P-1 veri sözleşmesinin kuralı; (a) sözleşmeyi bozar. (b) bir
yorumu ölçülmüş katkı gibi gösterir. İşaret kanıt değil, okumadır.

**Ne zaman işaret konur.** Üç koşul birlikte: arka arkaya hata sayısı eşiğin
altında, arada en az bir başarılı giriş var, aynı incident'ta başka kural
tetiklenmemiş. Zaman damgası eşitse sıra bilinemez ve giriş "arada" sayılmaz.

**Bilinen sınır.** Parola üçüncü denemeden önce bulunursa aynı biçim oluşabilir.
Bulgu bu yüzden silinmez ve panelde gizleme varsayılan olarak kapalıdır. Eski
sürümün kaydettiği bulgularda işaret yoktur.

---

## 13.8 İkinci veritabanı (v0.16.0)

### ADR-18 — Tek repository, iki veritabanı

**Bağlam.** ADR-4 "PostgreSQL'e geçişte yalnızca adaptör değişir" diyordu. Bu hiç
denenmemiş bir iddiaydı.

**Seçenekler.** (a) İkinci bir repository sınıfı; (b) SQLAlchemy gibi bir ORM;
(c) ortak SQL, farkları taşıyan küçük bir `Database` arayüzü.

**Karar.** (c). (a) 700 satırlık iki kopya demek ve zamanla ayrışır. (b) çalışan SQL'i
yeniden yazdırır ve büyük bir bağımlılık getirir. Fark gerçekte üç yerde: bağlanma,
yazma işlemini başlatma, sütun tipleri.

**İddianın denenmesinin gösterdikleri.**
- Çekirdek, korelasyon ve risk koduna **dokunulmadı**. Tek istisna motorda bir satır:
  `create_run` artık saklanan çalıştırmayı döndürüyor.
- O satır gerçek bir hatayı kapattı: aynı anda başlayan iki aynı analizden biri
  tekil parmak izine çarpıp çöküyordu. SQLite'ta da vardı (AIL-038).
- `REAL` PostgreSQL'de 4 bayttır; puanlar yuvarlanmış dönerdi. `DOUBLE PRECISION`.
- PostgreSQL metni sunucunun diline göre sıralar; bulgu ve kanıt sırası makineye
  bağlı olurdu. Metin sütunları `COLLATE "C"`. Testler bilerek Türkçe sıralı bir
  veritabanında koşar.
- SQLite'ın `BEGIN IMMEDIATE`'i tek yazar garantisi veriyordu; karşılığı işlem
  boyunca süren bir advisory lock.

**Bilinen sınır.** Kuyruk hâlâ süreç içinde (ADR-3): bir veritabanına tek `serve`.
PostgreSQL metinde NUL karakteri tutamaz; böyle bir olay taşıyan analiz SQLite'ta
çalışır, PostgreSQL'de `STORAGE_ERROR` verir ve geride kısmi sonuç bırakmaz. SQLite
geçmişini PostgreSQL'e taşıyan bir araç yok; dosyalar yeniden analiz edilir.

---

## 14. Karar özeti

| ADR | Karar | Reddedilen | Ana gerekçe |
|---|---|---|---|
| ADR-1 | Hexagonal mimari | Katmanlı, olay güdümlü | US-06 ve FR-5.2 yapısal garanti ister |
| ADR-2 | Doygunluk sınırlaması | Klipleme | Klipleme öncelik sırasını yok eder |
| ADR-3 | Süreç içi asyncio kuyruk | Celery + Redis | Broker kurulum ve CI şartlarını bozar |
| ADR-4 | SQLite + repository portu | Doğrudan PostgreSQL | Sıfır işletim; Postgres adaptör olarak açık kalır (ADR-18'de eklendi) |
| ADR-5 | Olay grafiği + union-find | Tek boyutlu gruplama | Yatay hareket ve püskürtme gruplamada görünmez |
| ADR-6 | Veriden türeyen referans zaman | `datetime.now()` | Duvar saati tekrarlanabilirliği bozar |
| ADR-7 | Taban çizgisi öğrenmesi varsayılan kapalı; açıkken parmak izine girer | Öğrenmeyi parmak izi dışında tutmak | Sessizce değişen puan tasarım tezine aykırı |
| ADR-8 | Kaynak dosyalar için çözümlenmiş yol + izin listesi | İstekteki yolu olduğu gibi okumak | Panel, okuma yüzeyini tarayıcıya açıyor |
| ADR-9 | Varlık kenarları yalnızca başarısız girişler arasında | Varlığı paylaşan her olayı bağlamak | 100k olayda tek bir 91.415 olaylık incident |
| ADR-10 | Yatay hareket = kısa sürede nadir varlıklara erişim | Tüm veride ya da pencerede farklı varlık saymak | 598, sonra 1.461 yanlış alarm |
| ADR-11 | Kural başına örüntü önceliği | Kurala kör model | Gerçek saldırgan en sona düşüyordu |
| ADR-12 | Yılsız/dilimsiz syslog damgası tahmin edilmez; `year` ve `tz` zorunlu | İçinde bulunulan yılı ve yerel dilimi varsaymak | Tahmin her pencereyi saatlerce kaydırır ve sonucu çalıştırılan makineye bağlar |
| ADR-13 | API anahtarı + üç rol; ayar değişikliği yalnızca admin; anahtar yönetimi yalnızca CLI; varsayılan kapalı ama kapalıyken ağa açılma reddedilir | Kullanıcı/parola hesapları; JWT; her zaman açık kimlik doğrulama | Hesap yönetimi kapsam dışı; JWT iptal edilemez; her zaman açık olsa yerel tek kişilik kullanım ve rehberin kabul akışı zorlaşırdı |
| ADR-14 | AI açıklaması yalnızca yerel modelden, doğrulanmış ve puandan bağımsız; model yoksa kural tabanlı metin | Bulut LLM API'si; açıklamayı puana katmak; doğrulamasız gösterim | Veri dışarı çıkmamalı (rehber kuralı); puan deterministik kalmalı; model uydurabilir
| ADR-15 | Analist kararı ayrı ve yalnızca eklenen bir tabloda; bulgu kimliği + kanıt içeriği özetine bağlı | Puanı düşürmek/gizlemek; çalıştırmaya ya da yalnızca bulgu kimliğine bağlamak | Puan saf fonksiyon kalmalı; aynı olay kimlikli başka veriye karar sızmamalı |
| ADR-16 | Eşik duyarlılığı: tek ayar değişir, bulgular ortak kanıtla eşleşir, hiçbir şey kaydedilmez, yalnızca CLI | Bulgu kimliğiyle karşılaştırma; sonuçları çalıştırma olarak saklama; API ucu | Kimlik kanıtla değişir; varsayımsal çalıştırma gerçek geçmişi kirletmemeli; tek istek onlarca analiz demek |
| ADR-17 | P-1 bulgusuna "yazım hatası olabilir" işareti; puan ve bulgu değişmez | Bulguyu üretmemek; puanı düşürmek | P-1 sözleşmenin kuralı; yorum, ölçülmüş katkı gibi gösterilmemeli |
| ADR-18 | Ortak SQL + küçük `Database` arayüzü; SQLite varsayılan, PostgreSQL seçenek | İkinci repository kopyası; ORM | Kopyalar ayrışır; ORM çalışan SQL'i yeniden yazdırır |
