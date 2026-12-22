# REQUIREMENTS — Phantom Core

**Proje:** Phantom Core — modüler güvenlik olay analiz platformu
**Challenge:** Operation Phantom / Challenge 002
**Sahibi:** İbrahim Çağrı Yalçın
**Sürüm:** 0.1.0-draft · Faz 01 çıktısı
**Tarih:** 2026-12-21

---

## 1. Amaç ve problem tanımı

Kurgusal bir güvenlik ekibi, farklı kaynaklardan (`auth`, `app`, `file`) gelen
olayları tek bir platformda toplamak, ilişkilendirmek ve önceliklendirmek istiyor.
Bugünkü problem olayların **toplanamaması** değil, **sıralanamaması**: bir analist
binlerce olayın hangisine önce bakacağını bilmiyor.

Phantom Core'un çözdüğü problem şudur: ham olay akışını, **neden o puanı aldığı
açıklanabilen** ve **aynı girdiyle aynı sonucu üreten** bir bulgu listesine çevirmek.

### 1.1 Tasarım tezi

> Bir risk puanı, gerekçesi okunamıyorsa ve tekrar üretilemiyorsa karar desteği
> değil, gürültüdür.

Bu tez üç tasarım kararını zorunlu kılar:

1. Her puan, **imzalı katkı listesi** ile birlikte üretilir (tek bir sayı yetmez).
2. Puanlama **saat bağımsızdır**; referans zaman veriden türetilir veya dışarıdan
   verilir. Duvar saati puanlamaya girmez.
3. Her analiz çalıştırması **parmak izi** ile kaydedilir; iki çalıştırma
   karşılaştırılabilir ve farkın kaynağı (veri / konfigürasyon / kural seti / kod)
   söylenebilir.

---

## 2. Paydaşlar ve kullanıcı senaryoları

| Rol | İhtiyaç |
|---|---|
| Güvenlik analisti | Hangi bulguya önce bakacağını ve puanın nedenini görmek |
| Tespit mühendisi | Çekirdeği değiştirmeden yeni kural/eklenti eklemek |
| Ekip lideri | İki analiz arasındaki farkın nereden geldiğini görmek |
| Denetçi | Bir sonucun aynı girdiyle yeniden üretilebildiğini doğrulamak |

### US-01 — Dosyadan analiz başlatma
**Analist olarak** elimdeki JSON/CSV olay dosyasını yükleyip analiz başlatmak
istiyorum, **böylece** hangi varlıkta ne olduğunu görebileyim.
*Kabul:* `POST /api/v1/analyses` çağrısı 10 saniyeden kısa sürede `202` ve bir
`run_id` döner; analiz arka planda ilerler.

### US-02 — Bozuk veriye rağmen sonuç alma
**Analist olarak** dosyada bozuk satırlar olsa bile analizin tamamlanmasını
istiyorum, **böylece** tek bir hatalı kayıt yüzünden iş durmasın.
*Kabul:* Geçersiz kayıtlar reddedilir, sebebiyle birlikte raporlanır, geçerli
kayıtlar işlenmeye devam eder.

### US-03 — Puanın gerekçesini görme
**Analist olarak** bir bulgunun 0-100 arası puanının hangi bileşenlerden
oluştuğunu görmek istiyorum, **böylece** puana güvenip güvenmeyeceğime karar
verebileyim.
*Kabul:* Her bulgu; katkı adı, katkı değeri ve insan tarafından okunabilir gerekçe
listesi taşır. Katkıların toplamı nihai puanla tutarlıdır.

### US-04 — Kanıta geri gitme
**Analist olarak** bir bulgunun hangi olaylardan üretildiğini görmek istiyorum,
**böylece** ham kayda inebileyim.
*Kabul:* Her bulgu, kaynak `event_id` listesini korur ve bu kimlikler veritabanındaki
olaylarla eşleşir.

### US-05 — Çok aşamalı saldırıyı tek olay olarak görme
**Analist olarak** "başarısız girişler → başarılı giriş → dosya değişikliği"
zincirini üç ayrı bulgu değil tek bir olay zinciri olarak görmek istiyorum,
**böylece** gerçek olayı parçalanmış halde incelemeyeyim.
*Kabul:* Aynı aktör/varlık üzerinden zaman penceresinde bağlanan bulgular bir
`incident` altında toplanır ve zincir derinliği risk puanına yansır.

### US-06 — Yeni kural ekleme
**Tespit mühendisi olarak** yeni bir analiz eklentisini çekirdek kodu
değiştirmeden eklemek istiyorum, **böylece** platformu çatallamak zorunda kalmayayım.
*Kabul:* Yeni eklenti yalnızca `plugins/` altına dosya ekleyerek ve konfigürasyona
bir satır yazarak devreye girer; `src/phantom_core/domain`, `core` ve `api`
altında hiçbir dosya değişmez. Bu, git diff ile kanıtlanır.

### US-07 — Tekrar çalıştırma
**Denetçi olarak** aynı veri ve aynı ayarla yapılan ikinci çalıştırmanın aynı
sonucu vermesini istiyorum, **böylece** rapora güvenebileyim.
*Kabul:* İki çalıştırmanın parmak izi aynıdır, bulgu kimlikleri ve puanları
aynıdır, veritabanındaki kayıt sayısı katlanmaz.

### US-08 — İki çalıştırmayı karşılaştırma
**Ekip lideri olarak** geçen haftaki analizle bugünkünü karşılaştırmak istiyorum,
**böylece** değişimin veriden mi ayar değişikliğinden mi geldiğini bileyim.
*Kabul:* `runs diff A B` komutu eklenen/kaybolan/puanı değişen bulguları ve
farkın kaynağını (veri hash'i, konfig hash'i, kural seti sürümü) raporlar.

---

## 3. Fonksiyonel gereksinimler

### FR-1 — Veri içe aktarımı
- FR-1.1 CSV ve JSON biçiminden içe aktarım (aynı veri sözleşmesi).
- FR-1.2 Şema doğrulaması: zorunlu alanlar, tip kontrolü, `severity` 0-4 aralığı,
  `timestamp` ISO 8601 UTC.
- FR-1.3 Tekrarlı `event_id` tespiti ve tekilleştirme; tekrar sayısı raporlanır.
- FR-1.4 Geçersiz kayıt reddedilir, **satır numarası ve ret sebebi** ile raporlanır.
- FR-1.5 Normalleştirme: zaman damgası UTC'ye, metin alanları kanonik forma çevrilir.
- FR-1.6 Ham log adaptörü (genişletme): sözleşme dışı bir kaynağı 7 alanlık
  sözleşmeye çeviren adaptör arayüzü. Çekirdek bu kaynağı tanımaz.

### FR-2 — Analiz ve eklentiler
- FR-2.1 Ortak `AnalysisPlugin` arayüzü; eklentiler konfigürasyon üzerinden seçilir.
- FR-2.2 En az iki çalışan eklenti.
- FR-2.3 Eklenti hatası analizi durdurmaz; o eklenti `failed` işaretlenir, diğerleri
  çalışmaya devam eder, sonuç raporunda görünür.
- FR-2.4 Her bulgu kaynak `event_id` listesini taşır.
- FR-2.5 Eklenti uyum testi takımı: her eklenti determinizm, çekirdeği değiştirmeme,
  kanıt kimliğini koruma ve boş girdi testlerini geçmek zorundadır.

### FR-3 — Korelasyon
- FR-3.1 **Asgari kural (sözleşme):** aynı `actor` + `asset_id` için 5 dakika
  içinde ≥3 `login_failed` → ilişkili bulgu.
- FR-3.2 **Genişletme:** olay grafiği üzerinden korelasyon. Düğüm = olay,
  kenar = zaman penceresi içinde paylaşılan `actor` veya `asset_id`.
- FR-3.3 Grafikte bağlı bileşenler `incident` olarak gruplanır.
- FR-3.4 Zincir örüntüleri: yatay hareket (aynı aktör, farklı varlıklar),
  parola püskürtme (aynı varlık, farklı aktörler), erişim sonrası etkinlik
  (başarılı giriş sonrası `file_changed` / `error`).
- FR-3.5 Korelasyon penceresi ve eşikleri konfigürasyondan okunur; kod sabiti değildir.

### FR-4 — Risk puanlama
- FR-4.1 Her bulgu için 0-100 aralığında puan.
- FR-4.2 Puan, adlandırılmış katkıların birleşimidir; her katkı değer + gerekçe taşır.
- FR-4.3 Katkı bileşenleri: temel şiddet, hacim (logaritmik), hız, varlık kritikliği,
  zincir derinliği, taban çizgisinden sapma, tazelik azalması.
  *v0.6.0 ile eklendi:* örüntü önceliği (`rule_prior`). Benchmark, kurala kör
  modelin gerçek saldırganı en sona koyduğunu gösterdi; bkz. ARCHITECTURE ADR-11.
- FR-4.4 Sınırlama **doygunluk** ile yapılır, klipleme ile değil; sıralama korunur.
- FR-4.5 Puanlama saf fonksiyondur: aynı (olaylar, konfig, referans zaman) girdisi
  aynı çıktıyı verir. Duvar saati, rastgelelik ve sözlük sırası puana giremez.
- FR-4.6 Risk seviyesi eşikleri (`info`/`low`/`medium`/`high`/`critical`)
  konfigürasyondan okunur.

### FR-5 — Kalıcılık
- FR-5.1 SQLite (v0.16.0'dan beri isteğe bağlı PostgreSQL); `events`, `findings`, `incidents`, `runs`, `contributions` tabloları.
- FR-5.2 Repository arayüzü; veritabanı değişimi çekirdeği etkilemez.
- FR-5.3 Tekrar kontrolü: aynı parmak izli çalıştırma yeni satır üretmez (idempotent).
- FR-5.4 Analiz geçmişi kalıcıdır ve sorgulanabilir.
- FR-5.5 Veritabanı hatası kontrollü sonuç döndürür; süreç çökmez.

### FR-6 — Çalıştırma parmak izi (genişletme)
- FR-6.1 Her çalıştırma için parmak izi = hash(veri içeriği + kural seti sürümü +
  konfig + kod sürümü).
- FR-6.2 Parmak izi bileşenleri ayrı ayrı saklanır.
- FR-6.3 İki çalıştırma karşılaştırılabilir; fark eden bileşen raporlanır.

### FR-7 — REST API
- FR-7.1 `POST /api/v1/analyses` — analiz başlatır, `202` + `run_id` döner.
- FR-7.2 `GET /api/v1/analyses/{run_id}` — durum: `queued`/`running`/`completed`/`failed`.
- FR-7.3 `GET /api/v1/analyses/{run_id}/findings` — bulgular ve risk gerekçeleri.
- FR-7.4 `GET /api/v1/analyses/{run_id}/report?format=json|csv` — rapor.
- FR-7.5 `GET /api/v1/health` — sağlık kontrolü.
- FR-7.6 Hata yanıtları açık ve tutarlı: HTTP kodu + makine okunur `error_code` +
  insan okunur mesaj.

### FR-8 — Asenkron çalışma
- FR-8.1 Analiz işi API isteğini bloklamaz.
- FR-8.2 İş durumu kalıcıdır; süreç yeniden başlasa da durum kaybolmaz.
- FR-8.3 Başarısız iş `failed` durumuna ve hata sebebine sahiptir.

### FR-9 — Raporlama
- FR-9.1 JSON ve CSV çıktı.
- FR-9.2 Rapor; geçerli / tekrarlı / hatalı kayıt sayılarını içerir.
- FR-9.3 Rapor; bulgular, kanıt kimlikleri ve risk gerekçelerini içerir.

### FR-10 — Loglama ve hata yönetimi
- FR-10.1 Merkezi, yapılandırılmış (JSON) loglama; her kayıt `run_id` taşır.
- FR-10.2 Üç hata sınıfı ayrı ele alınır: geçersiz veri, eklenti hatası, veritabanı hatası.
- FR-10.3 Hiçbir hata sessizce yutulmaz; her biri loglanır ve sonuca yansır.

---

## 4. Kabul ölçütleri (ortak asgari doğrulamalar)

Rehberdeki 7 satırlık örnek, `tests/e2e` içinde zorunlu kabul testidir.

| # | Senaryo | Beklenen | Test |
|---|---|---|---|
| AC-1 | İçe aktarım | 7 satırdan 5 geçerli benzersiz olay, 1 tekrar, 1 geçersiz | `test_acceptance_ingest` |
| AC-2 | Korelasyon | E01-E03 için ilişkili bulgu üretilir | `test_acceptance_correlation` |
| AC-3 | Risk | Bulgu 0-100 arası, gerekçeli, tekrarlanabilir puan alır | `test_acceptance_risk` |
| AC-4 | Kanıt | Bulgu E01, E02, E03 kimliklerini korur | `test_acceptance_evidence` |
| AC-5 | Raporlama | Rapor 5 geçerli / 1 tekrar / 1 hatalı sayılarını gösterir | `test_acceptance_report` |
| AC-6 | Tekrar çalıştırma | İkinci çalıştırma aynı sonucu verir, kayıt katlanmaz | `test_acceptance_rerun_idempotent` |

**Geçersiz kayıt gerekçesi (E06):** iki ayrı ihlal — `timestamp` ISO 8601 değil
(`invalid`) ve `severity` aralık dışı (`7` > 4). Rapor her iki sebebi de listeler.

---

## 5. Fonksiyonel olmayan gereksinimler

| Kod | Gereksinim | Ölçüt |
|---|---|---|
| NFR-1 | Tekrarlanabilirlik | Aynı girdi + aynı konfig → bayt düzeyinde aynı rapor |
| NFR-2 | Determinizm | Puanlamada duvar saati, rastgelelik, sözlük sırası yok |
| NFR-3 | Performans | 100.000 olay tek makinede 60 saniyenin altında işlenir |
| NFR-4 | Kurulum | Sıfırdan kurulum 3 komutla çalışır |
| NFR-5 | Tip kapsamı | `src/` altında tam tip imzası; `mypy --strict` temiz |
| NFR-6 | Test kapsamı | Satır kapsamı ≥ %85, CI'da eşik olarak zorlanır |
| NFR-7 | Tespit kalitesi | Etiketli senaryolarda F1 ≥ 0.85, CI'da eşik olarak zorlanır |
| NFR-8 | Taşınabilirlik | Linux ve Windows'ta CI yeşil, Python 3.10-3.13 |
| NFR-9 | Bağımlılık | Çekirdek analiz/korelasyon/risk mantığı yalnızca standart kütüphane |

---

## 6. Kapsam dışı

Bunlar bilinçli olarak kapsam dışıdır; teslim raporunda da böyle belirtilecektir.

- Gerçek hedef taraması, parola denemesi, saldırı otomasyonu, canlı istismar.
- Gerçek olay kayıtları, kişisel veri veya gizli anahtar işlenmesi/yüklenmesi.
- Dağıtık çalışma, çok düğümlü kuyruk, yatay ölçekleme.
- Kullanıcı hesapları, parola ve tek oturum açma (SSO). *Not (v0.8.0):* API
  anahtarı ve üç rollü yetkilendirme rehberin önerdiği ek olarak sonradan
  eklendi (ADR-13); kapsam dışı kalan, hesap yönetimidir.
- Gerçek zamanlı akış (streaming) alımı; platform toplu (batch) çalışır.
- Makine öğrenmesi ile tespit. Taban çizgisi istatistikseldir ve açıklanabilirdir;
  kara kutu model kullanılmaz.
- Üretim ortamı dağıtımı, yüksek erişilebilirlik, yedekleme.

---

## 7. Varsayımlar ve açık sorular

| # | Konu | Varsayım | Durum |
|---|---|---|---|
| Q-1 | Ortak değerlendirme paketi | Rehberdeki 7 satırlık örnek sözleşmeyi bağlayıcı kabul ediyorum; paket geldiğinde kabul testleri o sürüme sabitlenecek | Açık |
| Q-2 | Harici veri seti | AIT Log Data Set v1.1 sözleşme dışı ham log. Adaptör ile sözleşmeye çevrilecek; veri repoya **konmayacak** (CC BY-NC-SA) | Karar verildi |
| Q-3 | `event_type` sözlüğü | Örnekteki üç tip bağlayıcı değil; bilinmeyen tip reddedilmez, `unknown` olarak işlenir ve raporlanır | Karar verildi |
| Q-4 | Varlık kritikliği | Veri sözleşmesinde yok; konfigürasyondan okunur, tanımsız varlık için nötr değer | Karar verildi |
| Q-5 | Referans zaman | Veri setindeki en geç olay zamanı; `--now` ile ezilebilir | Karar verildi |

---

## 8. Doğrulama yöntemi

Her gereksinim en az bir otomatik testle eşlenir. Eşleşme tablosu
`TEST_REPORT.md` içinde tutulur ve CI çıktısıyla birlikte yayımlanır.
Testi olmayan gereksinim "yapıldı" sayılmaz.
