# Phantom Core

Modüler güvenlik olay analiz platformu: sentetik güvenlik olaylarını içe aktarır,
eklentilerle analiz eder, ilişkili bulguları olay zincirlerinde birleştirir,
**açıklanabilir ve tekrarlanabilir** bir risk puanı üretir ve sonuçları REST API
ile sunar.

> Operation Phantom / Challenge 002 — *"AI writes the code. You engineer the system."*

![tests](https://github.com/cagri-yalcin/phantom-core/actions/workflows/tests.yml/badge.svg)

| | |
|---|---|
| **Test** | 590 geçiyor · satır kapsamı %93 |
| **Performans** | 100.000 olay ≈ 7 sn (sınır 60 sn) · 100k olayda ortalama 3,2 yanlış alarm (0-9) |
| **Tespit kalitesi** | Ölçekte (100k olay, 20 tohum): gömülü saldırıların 4/4'ü her tohumda, precision ortalama 0,68 (0,40-1,00) · Kendi 18 senaryomuzda F1 1.000, kütüphanenin tavanı ([sınırlama 4](#bilinen-sınırlamalar)) |
| **Statik analiz** | `mypy --strict` temiz · `ruff` temiz |
| **CI** | Ubuntu + Windows × Python 3.10 / 3.13 |

![Phantom Core paneli](docs/assets/panel.png)

*Panel: bulgular puana göre sıralı; sağda seçili bulgunun puanını oluşturan sekiz
katkı, sıfır ekseninin iki yanına çizilmiş halde. Negatif katkılar (burada
tazelik azalması) puanı görünür biçimde aşağı çekiyor.*

---

## Tasarım tezi

> Bir risk puanı, gerekçesi okunamıyorsa ve tekrar üretilemiyorsa karar desteği
> değil, gürültüdür.

Platformun tamamı bu cümlenin sonuçlarından ibaret:

**Katkı bazlı risk.** Puan tek bir sayı değil; sekiz adlandırılmış, imzalı
katkının toplamı. Her katkı hangi girdiden hesaplandığını ve puanı neden
oynattığını taşıyor.

**Doygunluk, klipleme değil.** `min(toplam, 100)` on başarısız girişle beş yüz
başarısız girişi aynı puana oturtur ve analistin öncelik sırasını yok eder.
Doygunluk fonksiyonu aynı aralığı sıralamayı kaybetmeden verir.

**Grafik tabanlı korelasyon.** Olaylar hem aktör hem varlık üzerinden bağlanıyor.
Aktöre göre gruplamak parola püskürtmesini aktör başına gürültüye böler; varlığa
göre gruplamak yatay hareketi ilgisiz bulgulara böler. Grafik ikisini de tek
yapıda gösteriyor.

**Çalıştırma parmak izi.** Her analiz; veri, konfigürasyon, kural seti, kod ve
taban çizgisi durumundan türeyen bir parmak izi taşıyor. "Bu puan neden
değişti?" sorusunun cevabı tahmin değil, kayıt.

**Ölçülen tespit kalitesi.** Testin geçmesi kodun çalıştığını söyler, ne kadar
iyi tespit ettiğini söylemez. Etiketli senaryolarda precision/recall/F1 ölçülüyor
ve CI'da eşik olarak zorlanıyor.

---

## Kurulum

```bash
git clone https://github.com/cagri-yalcin/phantom-core.git
cd phantom-core
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Üç komut. Harici servis, broker veya veritabanı sunucusu gerekmez.

---

## Hızlı başlangıç

```bash
phantom-core --db phantom.db analyze data/samples/acceptance.csv
```

Rehberin 7 satırlık örneği için gerçek çıktı:

```
SUMMARY: {"valid_events": 5, "duplicate_records": 1, "invalid_records": 1,
          "total_records": 7, "incidents": 2, "findings": 1}
FINDING: P-1  55.46  medium  |  3 failed logins for 'u1' on LAB-01 within 120s
```

Puanın gerekçesi, raporun içinde:

| Katkı | Değer | Gerekçe |
|---|---:|---|
| `severity_base` | +12.50 | En yüksek şiddet 2/4 |
| `rule_prior` | +0.00 | P-1 sözleşme kuralı, örüntü önceliği yok |
| `volume` | +5.78 | 3 olay, eşik 3; logaritmik |
| `velocity` | +2.25 | 1.50 olay/dk, otomasyon referansı 10/dk |
| `asset_criticality` | +6.00 | LAB-01 kritikliği 0.80 |
| `chain_depth` | +10.00 | 3 aşamanın 2'si |
| `baseline_deviation` | +0.00 | Taban çizgisi yok (ilan edilmiş sıfır) |
| `recency_decay` | −0.13 | Kanıt 0.97 saat eski |
| **Puan** | **55.46** | `100 · (1 − e^(−36.40/45))` → `medium` |

### Diğer komutlar

```bash
phantom-core plugins                              # keşfedilen kuralları listele
phantom-core plugins check slow_spray             # kural sözleşmeye uyuyor mu?
phantom-core plugins new error_storm              # yeni kural için kurulabilir paket iskeleti
phantom-core --db phantom.db runs                 # çalıştırma geçmişi
phantom-core --db phantom.db diff RUN_A RUN_B     # iki çalıştırmayı karşılaştır
phantom-core --db phantom.db serve                # REST API'yi başlat
phantom-core --db phantom.db serve --allow-host phantom.lab   # başka bir adla erişilecekse

# CSV rapor, dosyaya
phantom-core --db phantom.db analyze olaylar.json --report csv --out rapor.csv

# Ayarı geçici olarak ez (parmak izine yansır, yani iz bırakır)
phantom-core --db phantom.db analyze olaylar.csv --set correlation.window_seconds=600

# Referans zamanı sabitle — puanlama asla duvar saatine bakmaz
phantom-core --db phantom.db analyze olaylar.csv --now 2026-06-01T00:00:00Z

# Boru hattında kapı olarak kullan: medium ve üzeri bulguda çıkış kodu 1
phantom-core --db phantom.db analyze olaylar.csv --fail-on medium

# Bulguların ATT&CK tekniklerini MITRE ATT&CK Navigator katmanı olarak ver
phantom-core --db phantom.db analyze olaylar.json --report attack-layer --out katman.json

# Paneli açmayacak birine verilecek PDF rapor (pip install -e ".[pdf]")
phantom-core --db phantom.db analyze olaylar.json --report pdf --out rapor.pdf
```

PDF raporda özet, puana göre sıralı bulgu tablosu ve en yüksek puanlı 25
bulgunun her biri için katkı çubukları ile gerekçeleri var. Aynı çalıştırma her
seferinde **aynı baytları** üretir (zaman damgası ya da rastgele kimlik
gömülmez). Girdiden gelen her metin kaçışlanır: reportlab'ın biçimlendirmesinde
`<img src=…>` diskten dosya okur, kaçışlanmasa bir olay dosyası raporun içine
analistin makinesindeki bir dosyayı gömdürebilirdi (AIL-026).

### Ham Linux `auth.log` (sshd / sudo)

Rehberin paylaştığı AIT veri setindeki sunucular sözleşme biçiminde değil, düz
syslog `auth.log` yazar. Adaptör bu satırları sözleşmeye çevirip **aynı
doğrulayıcıdan** geçirir; çekirdek adaptörün varlığını bilmez (ADR-1).

```bash
# ISO 8601 damgalı log (rsyslog varsayılanı): doğrudan
phantom-core --db phantom.db analyze data/samples/auth.log

# Klasik "Dec 31 23:58:10" damgası yıl ve saat dilimi taşımaz: ikisi de zorunlu
phantom-core --db phantom.db analyze data/samples/auth_rfc3164.log --year 2025 --tz +03:00
```

`.log` ve `auth.log*` uzantıları `sshd` biçimi olarak tanınır (`--format sshd`
ile de seçilir). Yıl ya da saat dilimi verilmezse satırlar **tahmin edilmez,
gerekçesiyle reddedilir** (ADR-12): yanlış tahmin edilen saat dilimi her
korelasyon penceresini saatlerce kaydırır. Örnek dosyalar sentetiktir, IP'ler
belgelendirme aralığındandır (RFC 5737).

Gerçek AIT verisi için `python scripts/fetch_ait.py` arşivi (3,4 GB) indirir,
yayımlanan MD5 ile doğrular ve yalnızca `auth.log` dosyalarını etiketleriyle
`data/external/ait/` altına çıkarır. Elle indirdiyseniz `--zip DOSYA` verin.
Veri CC BY-NC-SA 4.0; repoya girmez, paylaşılmaz.

---

## Web paneli

```bash
phantom-core --db phantom.db serve
# tarayıcıda: http://127.0.0.1:8000/dashboard
```

| Ne gösterir | |
|---|---|
| Çalıştırmalar | Geçmiş analizler, sayımlarıyla |
| Özet | Toplam / geçerli / tekrar / hatalı kayıt, olay zinciri ve bulgu sayısı |
| Bulgular | Puana göre sıralı, seviye renkleriyle |
| **Puanın gerekçesi** | Seçili bulgunun 8 katkısı, gerekçeleriyle, işaretli çubuk grafik olarak |
| Olay zincirleri | Aktörler, varlıklar ve aşamalar |
| Karşılaştır | İki çalıştırma arasındaki fark **ve farkın kaynağı** (veri / konfig / kural seti / kod) |
| Parmak izi | Çalıştırmanın beş bileşeni |

Zengin bir örnek için `data/samples/demo.json` seçin: 11 senaryo tek akışta, 9
bulgu, 1 tekrar, 1 hatalı kayıt. `python scripts/build_demo_dataset.py` ile
yeniden üretilir.

Panelin harici bağımlılığı yok: CDN, çerçeve ve derleme adımı yok. Veriler
sayfaya yalnızca `textContent` ile basılıyor ve sıkı bir CSP uygulanıyor;
ayrıntılar [SECURITY.md](SECURITY.md) bölüm 4.1'de.

---

## Performans ve ölçekte kalite

```bash
python scripts/benchmark.py --events 100000 --seed 7
```

Sabit tohumlu sentetik bir gün: 800 kullanıcı, 60 sunucu ve içine gömülmüş 4
bilinen saldırı. 20 farklı tohumda sonuç:

| | |
|---|---|
| Süre | ortalama **6,6 sn**, en kötü 7,3 sn (NFR-3 sınırı 60 sn) |
| Gömülü saldırılar | **4/4**, her tohumda |
| Yanlış alarm | 100 bin olayda 0-9, ortalama 3,2 |
| Precision | ortalama 0,68 (0,40-1,00) |
| "Yazım hatası olabilir" işaretliler ayrılınca | ortalama 0,95; işaretlenen saldırı yok |

Ölçek testi, küçük senaryoların göremediği üç tasarım hatasını ortaya çıkardı.
İlk çalıştırmada 100 bin olayda **600 yanlış alarm** vardı ve bütün ortam tek bir
91.415 olaylık olay zincirine bağlanıyordu. Bulunan hatalar ve düzeltmeleri:
[TEST_REPORT.md](TEST_REPORT.md) bölüm 9, kararlar ARCHITECTURE ADR-9, 10, 11.

---

### Diğer katılımcılar için: paylaşılabilir benchmark verisi

`scripts/generate_benchmark_data.py` **tek dosya ve yalnızca standart
kütüphane**; herhangi bir projeye kopyalanıp çalıştırılabilir. Sözleşmenin yedi
alanında CSV ve JSON, ayrıca hangi olayın gömülü saldırıya ait olduğunu söyleyen
bir `labels.json` üretir:

```bash
python scripts/generate_benchmark_data.py --events 100000 --seed 7 --out bench/
```

Saldırı olaylarının kimliği `A`, arka plan olaylarınınki `B` ile başlar. Bir
bulgunun kanıtı çoğunlukla `B` ise o bulgu sıradan trafikte verilmiş yanlış
alarmdır. Küçük, elle yazılmış bir örnek bu sayıyı veremez. Bu platformu ölçen
veri ile başkalarına verilen veri birebir aynıdır (aynı tohum, aynı çıktı;
`test_benchmark_generator.py`).

---

## REST API

```bash
phantom-core --db phantom.db serve        # http://127.0.0.1:8000
```

| Yöntem | Uç | Açıklama |
|---|---|---|
| `GET` | `/api/v1/health` | Sağlık, şema ve kod sürümü, anahtar gerekip gerekmediği |
| `GET` | `/api/v1/whoami` | Gönderilen anahtarın adı ve rolü |
| `POST` | `/api/v1/analyses` | Analiz başlatır → `202` + `run_id` |
| `GET` | `/api/v1/analyses/{run_id}` | Durum, sayımlar, parmak izi |
| `GET` | `/api/v1/analyses/{run_id}/findings` | Bulgular (`min_score`, `level` filtreleri) |
| `GET` | `/api/v1/analyses/{run_id}/findings/{finding_id}/explanation` | Bulgunun sade dille açıklaması (ADR-14) |
| `GET` | `/api/v1/analyses/{run_id}/findings/{finding_id}/evidence` | Kanıt olaylarının kendisi, zaman sırasıyla (`limit` ≤ 1000) |
| `POST` | `/api/v1/analyses/{run_id}/findings/{finding_id}/decisions` | Analist kararı kaydeder: `open`, `confirmed`, `false_positive` + gerekçe (ADR-15) |
| `GET` | `/api/v1/analyses/{run_id}/findings/{finding_id}/decisions` | Kararın geçmişi: kim, ne zaman, neden |
| `GET` | `/api/v1/triage/summary` | Kural başına, karar verilmiş bulgulardaki isabet |
| `GET` | `/api/v1/analyses/{run_id}/incidents` | Olay zincirleri |
| `GET` | `/api/v1/analyses/{run_id}/report` | `?format=json\|csv\|attack-layer\|pdf` |
| `GET` | `/api/v1/runs` | Çalıştırma geçmişi |
| `GET` | `/api/v1/runs/diff` | `?a=&b=` — fark ve farkın kaynağı |
| `GET` | `/api/v1/plugins` | Keşfedilen kurallar |
| `GET` | `/api/v1/sources` | Okunabilir olay dosyaları |
| `GET` | `/dashboard` | Web paneli |

Analiz işi isteği bloklamaz. İş, kimliği verildiği anda veritabanına yazılır:
kuyruktayken de sorgulanabilir, veri okunmadan başarısız olursa nedenini söyler,
sunucu yeniden başlarsa yarım kalan iş sessizce kaybolmaz, "başarısız" olarak
işaretlenir (AIL-028).

### Kanıt zaman çizelgesi

Panelde bulguya tıklayınca kanıt olayları varlık başına bir şeritte, zaman
sırasıyla görünür: parola denemesi tek şeritte sık noktalar, yanal hareket
şeritten şeride inen bir merdivendir. Komut satırında:

```bash
phantom-core evidence RUN_ID [FINDING_ID]     # varsayılan: en yüksek puanlı bulgu
```

### Ön değerlendirme: yazım hatası mı? (ADR-17)

P-1 rehberin kuralı: 5 dakikada 3 başarısız giriş, arada ne olduğuna bakmadan.
Sıradan trafikte bu çoğu zaman yanılan, giren, sonra yine yanılan biridir. Parola
denemesinde ise hatalar arka arkaya gelir. Arada başarılı giriş varsa ve arka
arkaya hata sayısı eşiğe hiç ulaşmıyorsa bulgu **"yazım hatası olabilir"** diye
işaretlenir: API ve JSON'da `hint`, CSV, PDF, `triage list` ve panelde. Bulgu
silinmez, puanı değişmez; panelde istersen gizlersin. Aynı zincirde başka bir
kural da tetiklendiyse işaret konmaz.

### Eşik duyarlılığı (ADR-16)

"Eşik neden 3? 4 olsaydı ne kaçardı?" sorusunun cevabı, kendi verinizde:

```bash
phantom-core sensitivity data/samples/demo.json
phantom-core sensitivity olaylar.json --key correlation.failed_login_threshold --values 2,3,4,5
```

```
setting                                      now  same findings for    what changes outside it
correlation.failed_login_threshold             3  3 to 5               at 2: +1 P-1; at 6: -1 P-1, -1 P-4
correlation.spray_distinct_actors              5  5 to 8               at 4: +1 P-3; at 10: -1 P-3
```

Her seferinde tek ayar değişir, hiçbir şey kaydedilmez. Yalnızca denenen değerler
hakkında konuşur. Bizim verimizdeki etiketli ölçüm ve her varsayılanın gerekçesi:
[docs/ESIKLER.md](docs/ESIKLER.md). 100 bin olayda bütün ayarlar yaklaşık 3 dakika sürer.

### Analist kararı (ADR-15)

Bir bulguya bakan kişi "gerçek tehdit" ya da "yanlış alarm" diyebilir: panelde
**Analist kararı** bölümü, API'de `…/decisions`, komut satırında:

```bash
phantom-core triage list RUN_ID
phantom-core triage set RUN_ID FINDING_ID false_positive --note "yedekleme hesabı"
phantom-core triage history RUN_ID FINDING_ID
phantom-core triage summary          # kural başına isabet
```

- Karar puanı, parmak izini ve raporları değiştirmez; bulguyu gizlemez.
- Yeniden çalıştırmada ve ayar değişikliğinde korunur. Olay kimlikleri aynı ama
  içeriği farklı başka bir veriye **taşınmaz**.
- Geçmiş yalnızca eklenir. Kararı verenin adı API anahtarından gelir, istekten değil.
- `summary` yalnızca karar verilmiş bulguları sayar; bakılmamış bulgular hakkında
  bir şey söylemez.

### AI destekli açıklama (ADR-14)

`GET /api/v1/analyses/{run_id}/findings/{finding_id}/explanation`, panelde
**Açıkla** düğmesi, komut satırında `phantom-core explain RUN_ID [FINDING_ID]`.

Varsayılan olarak katkı tablosundan **kural tabanlı** bir paragraf üretir.
`explain.enabled: true` ile Ollama uyumlu **yerel** bir model kullanılır:

- Puanı, seviyeyi ve parmak izini asla değiştirmez; açıklama karar girdisi değil.
- Model adresi bu makinede olmak zorunda (`127.0.0.1`, `::1`, `localhost`);
  başka bir adres yazılırsa sunucu hiç başlamaz. Yönlendirme izlenmez. Bulgu
  makineden çıkmaz.
- Çıktı gösterilmeden **doğrulanır**: metindeki her sayı ve her kural/ATT&CK
  kimliği bulguda geçmeli, "puan X" iddiası gerçek puanla eşleşmeli. Uyuşmayan
  kısım "doğrulanamayan" diye işaretlenir, gizlenmez.
- Bulgu başlıkları girdi dosyasından gelen adlar taşır, yani komut enjeksiyonu
  veriden gelebilir. Veri modele ayrı bir blokta "talimat değil, veri" diye
  verilir ve dönen metin yine aynı doğrulamadan geçer.
- **Gerçek modellerle denendi** (TEST_REPORT 9.5). Önerilen `llama3.1`; ekran kartı
  olmayan makinede bir yanıt 40-100 sn sürer. 1 ve 3 milyar parametreli küçük
  modellerin Türkçesi kullanışlı değil.
- Model yoksa ya da cevap vermezse kural tabanlı metne düşer ve bunu söyler.

```yaml
explain:
  enabled: true
  endpoint: "http://127.0.0.1:11434"   # ollama serve
  model: "llama3.1"
```

### API anahtarları ve roller (ADR-13)

Varsayılan kapalı: tek kişilik yerel kurulum aynen çalışır. Açıldığında her
istek bir anahtar ister ve anahtarın rolü neye izin verildiğini belirler.

| Rol | Ne yapabilir |
|---|---|
| `viewer` | Sonuçları okur: çalıştırmalar, bulgular, olay zincirleri, raporlar, farklar |
| `analyst` | + Ayarlanmış konfigürasyonla analiz başlatır, bulgulara karar verir |
| `admin` | + Tek bir analiz için puanlama ayarlarını değiştirir (`config_overrides`, yine izinli liste ve aralık içinde) |

```bash
phantom-core --db phantom.db keys create --name "SOC ekibi" --role analyst   # anahtar bir kez gösterilir
phantom-core --db phantom.db keys list                                       # id, ad, rol; sır asla
phantom-core --db phantom.db keys revoke 7c1cf552d8a4                        # anında geçersiz
phantom-core --db phantom.db serve --auth
curl -H "Authorization: Bearer pck_…" 127.0.0.1:8000/api/v1/runs
```

- Ayar değişikliği neden `admin`: eşiği düşürebilen bir analist, bir bulguyu
  başkasının kuyruğundan kaybettirebilir. Ayar puanın anlamını değiştirir.
- Anahtar yönetimi bilerek API'de **yok**, yalnızca veritabanının bulunduğu
  makinedeki CLI'da: çalınan bir anahtar yeni anahtar üretemez.
- Veritabanında yalnızca sırrın SHA-256 özeti durur; anahtar loglanmaz, panel onu
  URL'ye ya da sayfaya yazmaz (oturum deposunda tutar).
- Bir adres bir dakika içinde 10 hatalı deneme yaparsa 60 saniyeye kadar `429` alır.
- `serve`, anahtarlar kapalıyken `127.0.0.1` dışına dinlemeyi **reddeder**;
  güvenilir bir ağ için `--allow-unauthenticated` açık bir tercih olarak verilir.
- Hatalar: anahtar yok ya da geçersiz → `401 AUTH_REQUIRED`, rol yetmiyor →
  `403 ROLE_FORBIDDEN`.

API yalnızca `api.allowed_source_dirs` altındaki dosyaları okur (varsayılan
`data/`). Yol önce çözümlenir, sonra kontrol edilir; `../` ve dışarı işaret eden
sembolik bağlar `SOURCE_FORBIDDEN` ile reddedilir.

```bash
curl -X POST localhost:8000/api/v1/analyses \
  -H 'content-type: application/json' \
  -d '{"source":{"type":"csv","path":"data/samples/acceptance.csv"}}'
# {"run_id":"job-...","status":"queued"}

curl localhost:8000/api/v1/analyses/job-.../findings
```

Etkileşimli dokümantasyon: `http://127.0.0.1:8000/docs`.

### Hata sözleşmesi

```json
{ "error_code": "SOURCE_UNREADABLE", "message": "...", "details": null }
```

`VALIDATION_ERROR` / `HOST_NOT_ALLOWED` / `OVERRIDE_NOT_ALLOWED` 400 · `SOURCE_FORBIDDEN` 403 ·
`RUN_NOT_FOUND` 404 · `UNSUPPORTED_FORMAT` 415 · `SOURCE_UNREADABLE` / `CONFIGURATION_ERROR` 422 ·
`STORAGE_ERROR` 503.

### Ayar değişikliği (`config_overrides`)

İstek, tek bir analiz için ayar değiştirebilir; değişiklik parmak izine girer.
Yalnızca `api.allowed_overrides` listesindeki ayarlar, listedeki aralıkta ve
sayı olarak kabul edilir. Örnek: `correlation.window_seconds` 10-86400 sn,
`risk.rule_priors.*` 0-25. Eklentileri kapatmak, kural seti sürümünü ya da
okunabilir dizinleri değiştirmek API'den yapılamaz; istek kuyruğa girmeden
`400 OVERRIDE_NOT_ALLOWED` alır. Komut satırındaki `--set` yerel kullanıcının
tercihi olduğu için sınırlanmaz.

**Eklenti hatası HTTP hatası değildir.** Analiz tamamlanır, hatalı eklenti
`plugin_runs` altında `failed` görünür. Tek bir kuralın çökmesi, diğer kuralların
bulgularını görünmez yapmamalı.

---

## Docker

```bash
docker compose up --build
curl localhost:8000/api/v1/health
```

Port yalnızca makinenin kendi adresinde (`127.0.0.1:8000`) yayınlanır, çünkü
imaj API anahtarı olmadan başlar. Ağa açmak için anahtarları açın (aşağıda).

### PostgreSQL ile (ADR-18)

Varsayılan depo tek bir SQLite dosyası; sunucu gerekmez. Aynı geçmişi PostgreSQL'de
tutmak için kod değişmez, yalnızca adres değişir:

```bash
pip install -e ".[postgres]"
phantom-core --db postgresql://phantom@localhost:5432/phantom analyze data/samples/acceptance.csv

# ya da Docker ile, sunucusu dahil
export POSTGRES_PASSWORD=kendi-parolan
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up --build
```

Adres sırası: `--db`, sonra `PHANTOM_CORE_DB`, sonra konfigdeki `storage.database_url`.
Parolayı adrese yazmak yerine `PGPASSWORD` ya da `~/.pgpass` kullan. Entegrasyon ve
kabul testleri CI'da iki veritabanında da çalışır. 100 bin olay SQLite'ta 5,4 sn,
aynı makinedeki PostgreSQL'de 10,3 sn. Bir veritabanına tek `serve` bağlanmalı.

İmaj çok aşamalı; çalışma zamanında derleme aracı yok ve `phantom` adlı root
olmayan kullanıcı ile çalışıyor. Bağımlılıklar `requirements/runtime.lock`
dosyasındaki **sabit sürümlerden** kurulur, yani aynı commit bugün de bir ay
sonra da aynı imajı üretir. CI ise bilerek `pyproject.toml` aralıklarından
kurar: yeni bir bağımlılık sürümü bir şeyi bozarsa bunu teslimden önce CI
görür.

---

## Veri sözleşmesi

| Alan | Tür |
|---|---|
| `event_id` | benzersiz metin kimliği; tekrarlar yönetilir |
| `timestamp` | ISO 8601, UTC — zaman dilimsiz damga **reddedilir** |
| `source` | `auth`, `app`, `file` … |
| `asset_id` | varlık kimliği (örn. `LAB-01`) |
| `event_type` | `login_failed`, `login_success`, `file_changed` … |
| `severity` | tam sayı, 0-4 |
| `actor` | kurgusal kullanıcı/işlem kimliği |

CSV ve JSON (dizi veya JSON Lines) desteklenir. Aynı olay kümesi iki biçimde de
**aynı parmak izine** düşer: `data_hash` dosya adından ve satır sırasından
bağımsız.

Yalnızca yerel/sentetik veri işlenir — ayrıntı: [SECURITY.md](SECURITY.md).

---

## Tespit kuralları

| Kural | Nerede | Ne yakalar | MITRE ATT&CK |
|---|---|---|---|
| **P-1** | `failed_login_threshold` eklentisi | Aynı actor+asset, 5 dk içinde ≥3 `login_failed` — *sözleşmenin asgari kuralı* | T1110.001 |
| **P-2** | Korelatör | Yatay hareket: bir aktör 10 dk içinde **kendisi için nadir** ≥3 varlığa giriyor | T1021, T1078 |
| **P-3** | Korelatör | Parola püskürtme: bir varlıkta ≥5 farklı aktör başarısız | T1110.003 |
| **P-4** | Korelatör | Ele geçirme zinciri: başarısız girişler → başarılı giriş → erişim sonrası etkinlik | T1110, T1078 |
| **P-5** | `post_access_activity` eklentisi | Erişim sonrası etkinlik yığılması (≥1 olay şiddet ≥3) | T1078 |
| **P-6** | `sustained_pressure` eklentisi | Uzun pencereli süreklilik: 2 saatte ≥15 başarısız giriş | T1110.001 |
| **P-7** | Korelatör | Filo çapında püskürtme: ≥8 aktör, ≥2 varlık | T1110.003 |
| **P-8** | `account_pressure` eklentisi | Tek hesabın başarısız girişleri, bütün varlıklar toplanarak: 2 saatte ≥15 | T1110.001 |
| **P-9** | `slow_spray` eklentisi | Yavaş püskürtme: bir varlıkta 2 saatte, başarısız olup sonra da giremeyen ≥12 hesap | T1110.003 |

Hiçbir eşik kodda sabit değil; tümü [`config/default.yaml`](config/default.yaml)
içinde ve konfigürasyon parmak izine giriyor.

ATT&CK etiketi JSON raporunda ve API'de `attack`, CSV raporunda
`attack_techniques` olarak her bulguda yer alır ve panelde gösterilir. Etiket
puanlamaya girmez; tablo `src/phantom_core/report/attack.py` içinde, her kural
kanıtının desteklediği en dar tekniğe eşlenmiş durumda.

`--report attack-layer` (API'de `?format=attack-layer`) aynı teknikleri
[ATT&CK Navigator](https://mitre-attack.github.io/attack-navigator/) katmanı
(biçim 4.5) olarak verir: Navigator'da "Open Existing Layer" ile açılan dosyada
her teknik, arkasındaki en yüksek bulgu puanıyla renklenir; yorumunda hangi
kuralların ve bulguların olduğu yazar. Dosya parmak iziyle adlandırılır; aynı
veri ve ayar, bayt düzeyinde aynı dosyayı verir.

### Yeni kural eklemek

Bir dosya ve bir konfig satırı. P-6, P-8 ve P-9 eklenirken çekirdekte değişen satır sayısı:
**sıfır**.

```python
# src/phantom_core/plugins/builtin/my_rule.py
from phantom_core.domain.models import Event, Finding
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext


class MyRulePlugin(BasePlugin):
    plugin_id = "my_rule"
    rule_ids = ("R-100",)
    version = "1.0.0"

    def analyze(self, events, ctx):
        ...
```

```yaml
# config/default.yaml
plugins:
  enabled: [failed_login_threshold, post_access_activity, sustained_pressure, my_rule]
```

Eklenti, uyum test takımını geçmek zorunda — determinizm, girdiyi değiştirmeme,
kanıt bütünlüğü, boş girdi ve izolasyon:

```bash
pytest tests/unit/test_plugin_contract.py
```

Kural ayrı bir pakette de yaşayabilir; bu repoya dokunmak gerekmez:

```bash
phantom-core plugins new error_storm
pip install -e phantom-plugin-error-storm
phantom-core plugins check error_storm      # aynı sözleşme, pytest'siz
```

Kurulan paket yerleşik bir kuralın adını alamaz: `P-1` sessizce değiştirilemez. CI her
seferinde bu üç komutla gerçek bir paket kurup `src/` altında değişiklik olmadığını denetler.

Takım, keşfedilen her eklenti üzerinde otomatik parametrelenir; yeni kural için
test yazmayı hatırlamak gerekmez.

---

## Mimari

```
            ┌──────────── adaptörler ────────────┐
   CSV/JSON │                                     │ FastAPI
   SQLite   │   ports (Protocol) ← core → domain  │ JSON/CSV rapor
            └─────────────────────────────────────┘
```

Bağımlılık **içeri** akar. `domain` ve `core` hiçbir adaptör modülü import etmez;
bu bir gelenek değil, `tests/unit/test_dependency_boundaries.py` ile zorlanan bir
kural.

Tam diyagramlar, veri modeli, SQLite şeması, algoritma ayrıntıları ve on sekiz
mimari karar (ADR-1 … ADR-18) için: [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Testler

```bash
pytest                                      # 590 test (6 tanesi PostgreSQL ister, yoksa atlanır)
pytest -m unit                              # 375 (Hypothesis özellik testleri dahil)
pytest -m integration                       # 184
pytest -m e2e                               # 7  (AC-1 … AC-6)
pytest -m quality -s                        # 24 (senaryo kütüphanesi, ölçekte kalite, eşikler)
python scripts/benchmark.py --events 100000 # NFR-3: süre, doğru/yanlış alarm
pytest --cov=phantom_core --cov-fail-under=85
mypy && ruff check src tests scripts
python scripts/risk_scale_check.py          # risk ölçeği doğrulaması
```

Üç test türü özellikle anlatılmaya değer:

- **Özellik testleri** (`test_properties.py`, Hypothesis): örnek seçmek yerine
  "her kayıt ya kabul ya ret edilir, ikisi birden asla", "olayların sırası
  korelasyonu değiştirmez", "puan tekdüze ve sınırlı" gibi kuralları yüzlerce
  rastgele girdide dener. Pencere testinin gücü, eski bir hatayı geri koyup
  testin onu yakaladığı görülerek doğrulandı (AIL-020).
- **Doküman = davranış testleri** (`test_docs_match_behaviour.py`): README'deki
  katkı tablosu, örnek çıktı satırları, uç noktalar, kural listesi, `--set`
  anahtarları ve ARCHITECTURE'daki konfig alıntısı gerçek kodla karşılaştırılır.
  Bu dosyadaki bir sayı değişip kod değişmezse CI kırılır.
- **Ölçekte kalite** (`test_scale_quality.py`): 30 bin olaylık gerçekçi trafikte
  4 saldırının bulunduğunu ve yanlış alarm sayısını sabitler.

Gerçek çıktılar, karşılanmayan maddeler, geliştirme sırasında testlerin ve
benchmark'ın yakaladığı hatalar: [TEST_REPORT.md](TEST_REPORT.md).

---

## Dokümanlar

| Dosya | İçerik |
|---|---|
| [REQUIREMENTS.md](REQUIREMENTS.md) | Kullanıcı senaryoları, FR/NFR, kabul ölçütleri, kapsam dışı |
| [TESLIM.md](TESLIM.md) | **Buradan başla:** rehberin her maddesi ve kanıtının yeri |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diyagramlar, veri modeli, algoritmalar, panel, ADR-1 … ADR-18 |
| [ROADMAP.md](ROADMAP.md) | Fazlar, durum, özgün katkılar, bilinen eksikler |
| [AI_GUIDELINES.md](AI_GUIDELINES.md) | AI kuralları, proje bağlamı, kısıtlar |
| [AI_USAGE_LOG.md](AI_USAGE_LOG.md) | AI'ın ajan olarak nasıl kullanıldığı; 41 kayıt, **36'sı ret ya da düzeltme**, her biri gerçek commit'e bağlı |
| [docs/ESIKLER.md](docs/ESIKLER.md) | Her tespit eşiğinin ölçülmüş gerekçesi; koddan üretilir |
| [TEST_REPORT.md](TEST_REPORT.md) | Komutlar, ortam, gerçek sonuçlar, sınırlamalar |
| [SECURITY.md](SECURITY.md) | Kapsam, veri politikası, girdi güvenliği |
| [CHANGELOG.md](CHANGELOG.md) | Sürümler ve değişiklik geçmişi |
| [docs/DEMO.mp4](docs/DEMO.mp4) | 4 dk 35 sn'lik demo, sessiz ve altyazılı; AI açıklaması sahnesinde sahte bir yerel model çalışır |
| [docs/TEKNIK_RAPOR.pdf](docs/TEKNIK_RAPOR.pdf) | 3 sayfalık teknik rapor: mimari, algoritma, test özeti, AI kullanımı, sınırlamalar. `scripts/build_report.py` ile koddan üretilir; örnek puan tablosu motor çalıştırılarak hesaplanır |

---

## Bilinen sınırlamalar

Teslim raporunda da açıkça yazılı:

1. API anahtarları ve roller var (ADR-13) ama kullanıcı hesabı, parola ya da tek
   oturum açma (SSO) yok; anahtarlar CLI ile dağıtılır. TLS yok: ağa açarken
   önüne TLS sonlandıran bir ters vekil (reverse proxy) konmalı, yoksa anahtar
   ağda açık metin gider.
2. Taban çizgisi öğrenmesi varsayılan kapalı; açıkken tekrarlanabilirlik parmak
   izi üzerinden korunuyor ama öğrenme sonrası çalıştırma yeni bir çalıştırma
   sayılıyor (ADR-7).
3. İş kuyruğu tek süreçte (ADR-3). PostgreSQL geçmişi paylaşır, işi paylaştırmaz:
   ikinci bir `serve`, açılırken birincinin süren işlerini "yarım kaldı" sayar.
4. **F1 = 1.000, senaryo kütüphanesinin tavanıdır, gerçekliğin değil.**
   Kütüphaneyi de tespit mantığını da aynı kişi yazdı. İlk ölçüm 0.824'tü;
   bilerek zorlayıcı senaryolar eklendikten sonra üç boşluk bulunup kapatıldı.
   Ayrıntı: TEST_REPORT bölüm 5.
5. Ölçekte yanlış alarmların çoğu sözleşme kuralı P-1'den geliyor (5 dk'da 3
   kez şifre yanlış giren kullanıcılar); kural değiştirilmedi. Benchmark
   sonuçları üretecin varsayımları kadar gerçekçi (TEST_REPORT bölüm 9.3).
6. `auth.log` adaptörü yalnızca sshd ve sudo satırlarını okur. Kaynak IP okunur
   ama sözleşmede onu koyacak alan yoktur; IP tabanlı analiz bir sözleşme
   genişletmesi gerektirir, daha akıllı bir adaptör değil. Adaptör gerçek AIT
   dosyalarıyla değil, onların biçimindeki sentetik satırlarla test edildi:
   kurallar gerçek veri ve kişisel bilgi yüklemeyi yasaklıyor.

---

## Lisans

MIT — bkz. [LICENSE](LICENSE).
