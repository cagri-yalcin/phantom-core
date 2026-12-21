# AI_USAGE_LOG — Phantom Core

Bu günlük, projede yapay zekânın nasıl kullanıldığını, hangi önerilerin kabul
edildiğini ve **hangilerinin reddedildiğini** kayıt altına alır. Kurallar
`AI_GUIDELINES.md` içindedir.

Kullanılan araç: Claude (Anthropic) — Opus 5 / Opus 5.5.
Kod üretimi için AI kullanılmıştır; mimari kararlar, kabul ölçütleri ve
doğrulama proje sahibine aittir.

Kayıt alanları: tarih/faz · görev · prompt özeti · öneri · karar · gerekçe ·
test komutu ve gerçek sonuç · commit.

## Özet

| Kayıt | Konu | Karar | Nasıl yakalandı |
|---|---|---|---|
| AIL-001 | Rehberin asgarisi puan tablosunun hangi kalemlerini karşılamaz | Kabul | Puan tablosuyla kalem kalem eşleme |
| AIL-002 | Zenodo setini birincil girdi yapmak | **Ret** | Lisans (CC BY-NC-SA), boyut, sözleşme uyumsuzluğu |
| AIL-003 | Puanı `min(S, 100)` ile kliplemek | **Ret** | Sıralamayı yok ettiği için tasarım tezine aykırı |
| AIL-004 | İki mimari alternatif karşılaştırması | Kabul | Karar Faz 02'ye bırakıldı |
| AIL-005 | "Doygunluk asla 100'e ulaşmaz" iddiası | **Kısmi ret** | Betik çalıştırıldı: float64'te S≈1685'ten sonra 100.0 |
| AIL-006 | Celery + Redis | **Ret** | Kurulum şartı (NFR-4) ve kapsam dışı |
| AIL-007 | Taban çizgisini her çalıştırmada güncellemek | **Ret, yeniden tasarım** | AC-6 testi: aynı veriyle farklı puan |
| AIL-008 | Aynı kuralın korelatör ve eklentide iki kez üretilmesi | **Düzeltme** | Kod incelemesi; sınır testiyle sabitlendi |
| AIL-009 | Pencere kümelerinin `+1` ile birleştirilmesi | **Düzeltme** | `test_separate_bursts_stay_separate` kırıldı |
| AIL-010 | Takma adın kaybolmasına ilişkin ilk hipotez | **Hipotez reddedildi** | Çağrı izlendi: `INSERT OR REPLACE` cascade siliyor |
| AIL-011 | Kuyrukta çift `task_done()` | **Düzeltme** | API testleri kapanışta çöktü |
| AIL-012 | Ölçüm düzeneğinin ilk F1 = 1.000 sonucu | **Geçersiz sayıldı** | Kendini doğrulayan ölçüm; zor senaryolarla 0.824 |
| AIL-013 | Yerelde geçen testlerin CI'da toplanamaması | **Düzeltme** | İlk CI çalıştırması |
| AIL-014 | Senaryoları olduğu gibi birleştiren demo veri seti | **Ret** | Var olmayan bir saldırıyı "tespit etti" |
| AIL-015 | `tomllib` ile sürüm testi | **Düzeltme** | Python 3.10'da yok; CI'a gitmeden fark edildi |
| AIL-016 | Olay grafiği ve P-2'nin ilk tasarımı; ardından "pencere ekle" önerisi | **Ret (iki kez)** | 100k olay benchmark'ı: 600, sonra 1.461 yanlış alarm |
| AIL-017 | Tohum 2'deki sıralama için eşik/öncelik ince ayarı | **Ret** | Ölçümü yapan üretece göre ayar olurdu |

**17 kayıt: 2 kabul, 15 ret veya düzeltme.** Bu oran AI'ın kötü olduğunu
göstermiyor; doğrulanmadan kabul edilen hiçbir çıktı olmadığını gösteriyor.
15 düzeltmenin 10'u yalnızca çalıştırarak bulundu: test, betik, CI, izleme ya
da benchmark. Kod incelemesi tek başına bunları göstermiyordu.

---

## AIL-001 · 2026-12-21 · Faz 01 · Rehberin asgarisi ile puan tablosunun farkı

**Görev.** Challenge 002 rehberini puan tablosuyla karşılaştır; rehberi birebir
uygulamanın kaç puanı karşılamadığını çıkar.

**Prompt özeti.** Rehber PDF'i + puanlama tablosu verildi. "Rehberdeki zorunlu
maddeleri eksiksiz yapan bir proje, 150 puanın hangi kalemlerinde eksik kalır?"

**Öneri.** AI, zorunlu maddelerin Yazılım mimarisi / Teknik işlevsellik / Kod
kalitesi / Test kalemlerini büyük ölçüde karşıladığını, buna karşılık
Özgünlük (10), Teknik derinleşme (10), Ürünleşme (10), Gelişime açıklık (10) ve
Algoritma geliştirme (20) kalemlerinin asgari uygulamayla tam puan vermeyeceğini
çıkardı.

**Karar.** Kabul.

**Gerekçe.** Challenge 001'de alınan geri bildirim ("PDF'de yazan yapılmış ama
üstüne bir şey konmamış") bu çıkarımla birebir örtüşüyor. Rehber taban kabul
edildi; EK-1 … EK-6 özgün katkıları ROADMAP'e eklendi.

**Doğrulama.** Puan tablosu kalem kalem REQUIREMENTS ve ROADMAP maddeleriyle
eşlendi; eşleşmeyen kalem bırakılmadı.

**Commit.** `faz01: gereksinimler, yol haritası ve AI kuralları`

---

## AIL-002 · 2026-12-21 · Faz 01 · Harici veri setinin konumu

**Görev.** Organizatörün paylaştığı Zenodo bağlantısının (AIT Log Data Set v1.1)
projede nasıl kullanılacağına karar ver.

**Prompt özeti.** Bağlantı + rehberdeki "ortak JSON ve CSV dosyaları" maddesi
verildi. "Bu veri seti ortak değerlendirme paketi yerine geçer mi?"

**Öneri.** AI'ın ilk önerisi, veri setini projenin birincil girdisi olarak almak
ve ingest katmanını doğrudan onun formatına göre tasarlamaktı.

**Karar.** **Reddedildi / düzeltildi.**

**Gerekçe.** Üç somut sebep:
1. **Veri sözleşmesi uyuşmuyor.** Rehberin sözleşmesi 7 alanlı, tekil olay
   tabanlı. AIT seti ham log satırları (Apache access, auth.log, audit.log,
   Suricata, mail). Birincil girdi kabul edilirse çekirdek, sözleşme yerine bir
   log formatına bağlanır — rehberin "domain mantığı arayüzden ayrılmış" şartının
   tersi.
2. **Lisans.** Veri seti CC BY-NC-SA 4.0. MIT lisanslı bir repoya veri olarak
   konması lisans uyumsuzluğu üretir.
3. **Boyut.** 3,4 GB; CI'da indirilemez, repoya konamaz.

**Düzeltilmiş karar.** Sözleşme birincil girdi olarak kalır. Harici kaynak,
çekirdeği değiştirmeden sözleşmeye çeviren bir **adaptör** üzerinden bağlanır
(EK-6). Veri repoya konmaz; indirme betiği ve atıf verilir. Bu karar aynı zamanda
"çekirdeği değiştirmeden genişletilebilirlik" iddiasını ikinci kez kanıtlar.

**Doğrulama.** Zenodo kaydının lisansı ve dosya boyutları kaynağından okundu
(CC BY-NC-SA 4.0; AIT-LDS-v1_1.zip 3,4 GB).

**Commit.** `faz01: gereksinimler, yol haritası ve AI kuralları`

---

## AIL-003 · 2026-12-21 · Faz 01 · Risk puanında sınırlama yöntemi

**Görev.** 0-100 aralığının nasıl korunacağına karar ver.

**Prompt özeti.** "Katkılar toplandığında 100'ü aşabiliyor. Aralığı nasıl
koruyalım?"

**Öneri.** AI'ın ilk önerisi `min(total, 100)` ile klipleme idi.

**Karar.** **Reddedildi.**

**Gerekçe.** Klipleme bilgi yok eder: 10 başarısız giriş ile 500 başarısız giriş
aynı anda 100 puana oturur ve analist için öncelik sırası kaybolur. Bu, projenin
tasarım tezine ("puan karar desteğidir") doğrudan aykırı.

**Düzeltilmiş karar.** Doygunluk (saturation) fonksiyonu: puan, katkı toplamının
monoton artan ve 100'e asimptotik yaklaşan bir dönüşümüdür. Sıralama her zaman
korunur; hiçbir iki farklı katkı toplamı aynı puana oturmaz.

**Doğrulama.** Faz 03'te monotonluk ve sınır (0 ≤ puan ≤ 100) özellikleri
birim testi ile doğrulanacak: `pytest tests/unit/test_risk_bounds.py`.

**Commit.** Faz 03'te bağlanacak.

---

## AIL-004 · 2026-12-21 · Faz 01 · Mimari alternatifler

**Görev.** Mimari için en az iki alternatif ve karşılaştırma iste.

**Prompt özeti.** Gereksinimler verildi. "Klasik katmanlı mimari ile hexagonal
(ports & adapters) arasında, 'çekirdeği değiştirmeden eklenti ekleme' ve 'iki
içe aktarım biçimi + iki veritabanı seçeneği' gereksinimleri açısından
avantaj/risk/maliyet karşılaştırması yap."

**Öneri.** İki alternatif ve karşılaştırma üretildi.

**Karar.** Karşılaştırma kabul edildi; nihai karar Faz 02'de ARCHITECTURE.md
içinde ADR-1 olarak yazılacak.

**Gerekçe.** Mimari kararın gereksinim dokümanı tamamlanmadan sabitlenmesi
erken bağlanma olurdu.

**Doğrulama.** Faz 02 çıkışında, seçilen mimarinin "eklenti eklerken çekirdek
dosyaları değişmiyor" iddiası git diff ile gösterilecek.

**Commit.** Faz 02'de bağlanacak.

---

> Sonraki kayıtlar fazlar ilerledikçe eklenecektir. Testi çalıştırılmamış hiçbir
> sonuç bu dosyaya yazılmaz.

---

## AIL-005 · 2026-12-21 · Faz 02 · Doygunluk fonksiyonu hakkındaki yanlış iddia

**Görev.** ARCHITECTURE bölüm 7.2'deki sınırlama iddialarını doğrula.

**Prompt özeti.** "Doygunluk fonksiyonunun özelliklerini yaz: monotonluk, aralık,
ve iki farklı girdinin aynı puana oturup oturmayacağı."

**Öneri.** AI şu üç özelliği yazdı: (1) monoton artan, (2) `0 ≤ puan < 100`,
(3) *"asimptotik olduğu için hiçbir zaman 100'e ulaşmaz, dolayısıyla farklı iki
`S` asla aynı puana oturmaz."*

**Karar.** Birinci ve ikinci kabul; **üçüncü reddedildi.**

**Gerekçe.** İddia matematikte doğru ama uygulamada yanlış. `scripts/risk_scale_check.py`
betiği yazılıp çalıştırıldığında, `τ = 45` için puanın `S ≈ 1685` değerinden
itibaren float64'te **tam olarak** `100.0` olduğu görüldü — `e^(−1685/45)` çift
duyarlıklı kayan noktada 0'a yuvarlanıyor. Yani "asla aynı puana oturmaz"
cümlesi, yeterince büyük `S` için yanlış. Doküman "matematikte doğru, kayan
noktada değil" ayrımını yapacak şekilde düzeltildi ve pratik sınır
(`S_max = 100`, güncel kural setinin pozitif katkı bütçesi) yazıldı.

**Yan bulgu.** Aynı betik `τ = 60` ile `S_max` puanının `81.1` çıktığını
gösterdi; bu, `critical` eşiğini (80) pratikte erişilemez yapıyordu. `τ` 45'e
çekildi, `S_max` puanı `89.16` oldu.

**Test komutu ve gerçek sonuç.**
```
$ python scripts/risk_scale_check.py
0 <= S <= 2000 araliginda monoton artan ve sinirli: True
puan float64'te ilk kez 100.0'a esitleniyor: S = 1685
mevcut kural setinin pozitif katki butcesi: S_max = 100
S_max puani = 89.16  -> tavan bastirilmiyor
```

**Ders.** "Fonksiyon asimptotiktir" gibi matematiksel doğru ifadeler, kayan
nokta aritmetiğinde doğrulanmadan dokümana yazılmamalı. AI çıktısındaki hata
mantık hatası değil, **uygulama bağlamının atlanmasıydı**; bu tür hatalar
yalnızca çalıştırarak yakalanır.

**Commit.** `faz02: mimari, veri modeli ve ADR kararlari`

---

## AIL-006 · 2026-12-21 · Faz 02 · Asenkron çalışma için broker önerisi

**Görev.** FR-8 (asenkron çalışma) için teknoloji seç.

**Prompt özeti.** "Analiz işi API isteğini bloklamamalı, durum takibi ve hata
durumu olmalı. Seçenekleri karşılaştır."

**Öneri.** AI, Celery + Redis kombinasyonunu birincil öneri olarak sundu
(olgun, yaygın, yeniden deneme desteği var).

**Karar.** **Reddedildi.**

**Gerekçe.** İki gereksinim ihlali: NFR-4 "sıfırdan kurulum 3 komutla çalışır"
şartı harici bir broker servisiyle bozulur; ayrıca gereksinimler bölüm 6'da
dağıtık çalışma açıkça **kapsam dışı**. Gereksinim "bloklamamak", "ölçeklenmek"
değil. Süreç içi `asyncio` kuyruğu + veritabanında tutulan iş durumu bu
gereksinimi karşılıyor ve ek bağımlılık getirmiyor.

**Düzeltilmiş karar.** `JobQueue` portu tanımlandı; süreç içi asyncio adaptörü
varsayılan. Ölçekleme gerekirse Celery, çekirdek değişmeden ikinci adaptör
olarak eklenebilir. Karar ADR-3 olarak yazıldı.

**Doğrulama.** Faz 04'te `docker compose up` sonrası kurulum adımı sayılacak;
3 komut şartı ölçülecek.

**Commit.** `faz02: mimari, veri modeli ve ADR kararlari`

---

## AIL-007 · 2026-12-21 · Faz 03 · Taban çizgisi öğrenmesi tekrarlanabilirliği bozuyordu

**Görev.** Tekrar çalıştırma kabul testini (AC-6) yaz ve doğrula.

**Prompt özeti.** "Aynı dosyayı iki kez çalıştır; run_id, parmak izi, puanlar ve
tablo kayıt sayıları aynı mı?"

**Öneri.** AI'ın ilk tasarımında taban çizgisi (`baseline_deviation`) her
çalıştırmada otomatik güncelleniyordu ve bu durum parmak izine girmiyordu.

**Karar.** **Reddedildi / yeniden tasarlandı.**

**Gerekçe.** Testi yazarken çelişki ortaya çıktı: birinci çalıştırma taban
çizgisini yazıyor, ikinci çalıştırma onu okuyor. Yani **aynı veri ve aynı
ayarla ikinci çalıştırma farklı puan üretiyor** — NFR-1 ve AC-6 doğrudan
ihlal. Üstelik parmak izi aynı kaldığı için sistem bu farkı "aynı çalıştırma"
gibi gösteriyor, `runs diff` de nedenini söyleyemiyordu. Bu, projenin tasarım
tezinin ("puan neden değiştiği söylenebilmeli") tam tersi.

**Düzeltilmiş karar (ADR-7).** İki parçalı:
1. `risk.baseline.enabled` varsayılan `false`; kapalıyken katkı ilan edilmiş
   sıfır, çalıştırma girdilerinin saf fonksiyonu.
2. Açıkken taban çizgisi tablosunun özeti parmak izinin beşinci bileşeni olur,
   böylece öğrenme sonrası çalıştırma dürüstçe yeni bir çalıştırma sayılır ve
   farkın kaynağı `baseline_state` olarak raporlanır.

**Test komutu ve gerçek sonuç.** Aynı CSV iki kez, ardından aynı verinin JSON
biçimi bir kez çalıştırıldı:
```
run1 id: run-9c591f699261 | fp: 54b055581ca34adf
run2 id: run-9c591f699261 | fp: 54b055581ca34adf
run3 id (JSON): run-9c591f699261 | fp: 54b055581ca34adf
ayni run_id: True
ayni puan: True
kayit sayilari: runs=1 events=5 findings=1 finding_evidence=3
                contributions=7 incidents=2 plugin_runs=2  (uc calistirmada da ayni)
KATLANMA YOK: True
```
CSV ve JSON biçimlerinin aynı `run_id`'ye düşmesi, `data_hash`'in dosya adından
ve satır sırasından bağımsız olduğunu da doğruluyor.

**Ders.** Durum okuyan bir puanlama fonksiyonu, o durum parmak izine girmeden
"tekrarlanabilir" sayılamaz. Hata mimari dokümanda değil, uygulama ile dokümanın
kesiştiği yerde ortaya çıktı; yalnızca testi yazarken görüldü.

**Commit.** `faz03: cekirdek, eklentiler, korelasyon, risk ve kalicilik`

---

## AIL-008 · 2026-12-21 · Faz 03 · Aynı kuralın iki yerde üretilmesi

**Görev.** Rehberin asgari korelasyon kuralını (P-1) nereye yerleştir.

**Prompt özeti.** "Asgari kural hem korelatörde hem eklentide var; hangisi kalsın?"

**Öneri.** AI'ın ilk kodunda P-1 hem `GraphCorrelator` içinde hem de
`failed_login_threshold` eklentisinde üretiliyordu; çıktıda içerik türevli
kimlik sayesinde tekilleşiyor, bu yüzden hata görünmüyordu.

**Karar.** Korelatördeki kopya **silindi**.

**Gerekçe.** Çıktı doğru olsa bile aynı kuralın iki gerçeklenmesi, birinin
sessizce bayatlamasına açık kapı bırakır: eşik mantığı bir tarafta düzeltilip
diğerinde unutulabilir. Ayrıca rehber "ortak arayüz üzerinden en az iki çalışan
eklenti" istiyor; asgari kuralı eklenti olarak gerçeklemek bu şartı gerçek
işlevle karşılıyor. Korelatör yalnızca grafiğe ihtiyaç duyan örüntüleri
(P-2 yatay hareket, P-3 püskürtme, P-4 ele geçirme zinciri) üretiyor.

**Yan düzeltme.** Pencere yardımcıları (`sliding_window_hits`,
`distinct_actor_windows`) `correlate` paketinden `domain/windows.py` içine
taşındı. Aksi halde eklenti `phantom_core.correlate` import etmek zorunda
kalıyordu ve "eklenti yalnızca domain ve ports import eder" sözleşmesi
yazılı olarak doğru, fiilen yanlış olacaktı.

**Doğrulama.** `tests/unit/test_dependency_boundaries.py` eklenti import
grafiğini kontrol ediyor.

**Commit.** `faz03: cekirdek, eklentiler, korelasyon, risk ve kalicilik`

---

## AIL-009 · 2026-12-21 · Faz 05 · Pencere kümelerinin hatalı birleştirilmesi

**Görev.** Kayan pencere yardımcısı için sınır durumu testleri yaz.

**Prompt özeti.** "Üç olay 4'er dakika arayla verilirse 5 dakikalık pencere
kuralı tetiklenmeli mi? Bir saat arayla iki ayrı patlama tek bulgu mu olmalı?"

**Öneri.** AI'ın yazdığı `_merge_spans` çakışan pencere isabetlerini
`start <= merged[-1][1] + 1` koşuluyla birleştiriyordu.

**Karar.** **Reddedildi / düzeltildi.**

**Gerekçe.** `+ 1` indis komşuluğunu birleşme sebebi sayıyor. İki patlama bir
saat arayla olsa bile indis uzayında komşu olabilir; o durumda kod bunları tek
bir "60 dakikalık patlama" olarak raporluyordu — fiziksel olarak imkânsız bir
bulgu. Doğrusu yalnızca **gerçek çakışmada** birleştirmek: süreklilik zaten
çakışmayla ele alınıyor, çünkü tetiklenmeye devam eden bir kayan pencere indis
paylaşan isabetler üretir.

**Test komutu ve gerçek sonuç.**
```
$ pytest tests/unit/test_windows.py::test_separate_bursts_stay_separate
FAILED  assert 1 == 2
# duzeltme sonrasi
$ pytest tests/unit/test_windows.py -q
7 passed
```

**Ders.** Bu hata, kodun çıktısı "makul göründüğü" için incelemede gözden
kaçabilirdi. Yakalayan şey, davranışın **ne olması gerektiğini** önce yazmaktı.

**Commit.** `faz05: testler, CI, docker, guvenlik ve tespit kalitesi olcumu`

---

## AIL-010 · 2026-12-21 · Faz 05 · INSERT OR REPLACE'in cascade yan etkisi

**Görev.** API'nin kuyruğa aldığı iş kimliğinin, motor aynı parmak izli
çalıştırmayı yeniden kullandıktan sonra da sorgulanabilir kalmasını sağla.

**Prompt özeti.** "Takma ad tablosu ekledim ama `resolve_run_id` hâlâ takma adı
döndürüyor. Kayıt yazılmıyor gibi; sebep ne olabilir?"

**Öneri.** AI'ın ilk hipotezi yabancı anahtar kısıtının yazmayı engellediğiydi.

**Karar.** Hipotez **doğrulanmadı**, izleme ile kök neden bulundu.

**Gerekçe ve kök neden.** `add_run_alias` izole olarak çalışıyordu; motor
içinde çalışmıyordu. Çağrı izlendiğinde fonksiyonun **doğru argümanlarla
çağrıldığı** ama satırın sonradan kaybolduğu görüldü. Sebep: `create_run`
içindeki `INSERT OR REPLACE INTO runs`. SQLite, birincil anahtar çakışmasında
REPLACE'i **DELETE + INSERT** olarak uygular; bu da `run_aliases` üzerindeki
`ON DELETE CASCADE` kısıtını tetikleyip takma adı sessizce siliyordu.

**Düzeltme.** İki parçalı:
1. `INSERT OR REPLACE` yerine `INSERT ... ON CONFLICT(run_id) DO UPDATE SET …`.
   Upsert satırı yerinde bırakır, silmez.
2. Takma ad kaydı `create_run` **sonrasına** alındı, böylece hiçbir anda
   olmayan bir satıra işaret etmiyor.

**Test komutu ve gerçek sonuç.**
```
$ pytest tests/integration/test_repository.py -q
13 passed
```

**Ders.** Bu, AI'ın ürettiği koddaki bir mantık hatası değil, SQLite'ın
belgelenmiş ama sezgiye aykırı bir davranışıydı. Aynı `INSERT OR REPLACE`
`events`, `findings` ve `contributions` tablolarını da sessizce silebilirdi.
Hipotezle yetinmeyip çağrıyı izlemek gerekti.

**Commit.** `faz04: REST API, asenkron kuyruk, raporlama ve test paketi`

---

## AIL-011 · 2026-12-21 · Faz 05 · Kuyrukta çift task_done

**Görev.** API entegrasyon testlerini çalıştır.

**Öneri / hata.** AI'ın yazdığı `AsyncioJobQueue._worker`, `asyncio.CancelledError`
dalında `task_done()` çağırıp yeniden fırlatıyordu; `finally` bloğu da aynı
çağrıyı yapıyordu.

**Karar.** İptal dalındaki çağrı **silindi**.

**Gerekçe.** `finally` her durumda çalışır, dolayısıyla iptalde `task_done()`
iki kez çağrılıyor ve `ValueError: task_done() called too many times` hatası
veriyordu. Hata yalnızca kapanışta görünüyordu, bu yüzden normal çalışmada
fark edilmiyordu.

**Test komutu ve gerçek sonuç.**
```
$ pytest tests/integration/test_api.py -q
# oncesi: ERROR ... ValueError: task_done() called too many times
# sonrasi:
16 passed
```

**Commit.** `faz04: REST API, asenkron kuyruk, raporlama ve test paketi`

---

## AIL-012 · 2026-12-21 · Faz 05 · Ölçüm düzeneğinin kendini doğrulaması

**Görev.** Tespit kalitesi ölçüm düzeneğini kur ve ilk ölçümü al.

**Prompt özeti.** "Etiketli sentetik senaryolar üret ve precision/recall/F1
hesapla."

**Öneri.** AI sekiz senaryo üretti; ilk ölçüm **F1 = 1.000** verdi.

**Karar.** Sonuç **geçersiz sayıldı**, kütüphane yeniden yazıldı.

**Gerekçe.** Hem tespit mantığını hem senaryoların etiketlerini aynı taraf
yazdığında ölçüm kaçınılmaz olarak 1.000 verir ve hiçbir şey ölçmez. 1.000
değeri "sistem mükemmel" demek değil, "kütüphane kolay" demekti. Bir ölçüm
düzeneği kendini doğruluyorsa, düzenek değil tiyatrodur.

**Düzeltilmiş yaklaşım.** Kütüphaneye, mevcut kuralların **bilerek kaçırdığı**
üç zorlayıcı senaryo eklendi (yavaş kaba kuvvet, dağıtık püskürtme, paylaşılan
terminal) ve etiketler "bu detektörün yaptığı" değil, **"doğru bir detektörün
yapması gereken"** şey olarak yazıldı. Ölçüm 0.824'e düştü ve üç somut boşluk
görünür hale geldi.

**Gerçek sonuç — önce.**
```
TOTAL                          7   1   2      0.875    0.778  0.824
```

**Sonrasında yapılanlar.** P-6 (uzun pencereli süreklilik kuralı), P-7 (filo
çapında püskürtme) ve paylaşılan terminal bastırma sezgiseli eklendi. Üçünün de
gerekçesi `TEST_REPORT.md` bölüm 5.2'de.

**Gerçek sonuç — sonra.**
```
TOTAL                          9   0   0      1.000    1.000  1.000
```

**Dürüstlük notu.** Bu ikinci 1.000 da kütüphanenin tavanıdır, gerçekliğin
değil. `TEST_REPORT.md` bölüm 5.1 ve 5.3 bunu ve kalan sınırlamaları açıkça
yazıyor.

**Ders.** Bir metriğin yüksek çıkması iyi haber değildir; metriğin **ne ölçtüğü**
sorulmadan okunan her sayı yanıltıcıdır.

**Commit.** `faz05: testler, CI, docker, guvenlik ve tespit kalitesi olcumu`

---

## AIL-013 · 2026-12-21 · Faz 05 · CI'ın yakaladığı import hatası

**Görev.** Projeyi GitHub'a push et ve CI'ı yeşile al.

**Öneri / hata.** Testler yerelde `PYTHONPATH=src` ile çalıştırıldığı için
`from tests.conftest import ...` satırları sorunsuz çözülüyordu. Temiz bir
checkout'ta — yani CI'da — `tests` bir paket olmadığından beş test modülü
`ModuleNotFoundError: No module named 'tests'` ile toplanamadı.

**Karar.** Düzeltildi; ayrıca yerel doğrulama yöntemi değiştirildi.

**Gerekçe.** Hata kodda değil, **doğrulama ortamında**ydı: yerel çalıştırma
ortamı CI'dan farklıydı, dolayısıyla 168 testin geçmesi hiçbir şey garanti
etmiyordu. İki parçalı düzeltme:
1. `tests/`, `tests/unit/`, `tests/integration/`, `tests/e2e/` altına
   `__init__.py` eklendi.
2. `pyproject.toml` içinde `pythonpath = ["src", "."]` — depo kökü sys.path'e
   giriyor, böylece `tests` paketi PYTHONPATH'ten bağımsız çözülüyor.

**Test komutu ve gerçek sonuç.** Bundan sonra yerel doğrulama CI'ı taklit
ediyor, yani ortam değişkeni olmadan:
```
$ env -u PYTHONPATH python3 -m pytest -q
168 passed
```

**Ders.** "Bende çalışıyor" bir doğrulama değildir. Yerel ortam CI'dan farklıysa
test sayısı da kapsam da yanıltıcıdır. İlk CI çalıştırması bu yüzden değerliydi:
dokuz saatlik geliştirmenin görmediğini ilk iki dakikada gösterdi.

**Commit.** `fix(ci): tests paketini PYTHONPATH'ten bagimsiz cozulebilir yap`

---

## AIL-014 · 2026-12-21 · Faz 06 · Demo veri setinin uydurduğu bulgu

**Görev.** Panelde gösterilecek zengin bir örnek veri seti üret.

**Prompt özeti.** "Etiketli senaryoların hepsini tek bir olay akışında birleştir,
bir tekrar ve bir hatalı kayıt ekle."

**Öneri.** AI senaryoların olaylarını olduğu gibi tek dosyada birleştirdi.

**Karar.** **Reddedildi / düzeltildi.**

**Gerekçe.** Birleştirilmiş veri analiz edildiğinde en üstte şu bulgu çıktı:
*"Fleet-wide password spraying: 30 actors across 11 assets within 360s"*. Böyle
bir senaryo yok. Bütün senaryolar aynı başlangıç saatini kullandığı için farklı
saldırıların başarısız girişleri zamanda üst üste bindi ve korelatör bunları —
**doğru olarak** — tek bir filo çapında püskürtme gibi okudu. Yani hata
detektörde değil, veri setindeydi: birleştirme, var olmayan bir saldırı
uydurmuştu. Demoda bu bulguyu göstermek, sistemin ne yaptığını yanlış anlatmak
olurdu.

**Düzeltme.** Her senaryo bir öncekinden 3 saat sonra başlayacak şekilde zamanda
kaydırıldı; bu, korelasyon penceresinin (5 dk) ve P-6 penceresinin (2 sa)
üzerinde.

**Gerçek sonuç — önce.**
```
74.93 high  P-7  Fleet-wide password spraying: 30 actors across 11 assets within 360s
```
**Gerçek sonuç — sonra.** 9 bulgu, her biri etiketli bir senaryoya karşılık
geliyor; paylaşılan terminal senaryosu sessiz kalıyor; en üstte beklendiği gibi
tam ele geçirme zinciri (P-4, 72.75).

**Ders.** Sentetik veri birleştirmek tarafsız bir işlem değil; zaman ekseni
paylaşıldığında senaryolar birbirinin bağlamı olur. Bir demo, ölçülmüş
davranışı göstermeli, birleştirmenin yan etkisini değil.

**Commit.** `faz06: web paneli, kaynak izin listesi ve demo veri seti`

---

## AIL-015 · 2026-12-21 · Faz 06 · Sürüm numarası sapması

**Görev.** Panelin üst çubuğunda kod sürümünü göster.

**Bulgu.** Panel `v0.2.0` gösterdi. Yayımlanmış sürüm `v0.4.0`, `pyproject.toml`
ise `0.1.0` diyordu: üç yerde üç farklı sürüm. Bu kozmetik değil, çünkü
`CODE_VERSION` çalıştırma parmak izine giriyor; yanlış sürüm her çalıştırmayı
yanlış etiketliyor.

**Karar.** İki değer 0.5.0'a hizalandı ve eşitliği zorlayan bir test eklendi.

**AI önerisinin düzeltilmesi.** AI'ın ilk yazdığı test `tomllib` kullanıyordu.
`tomllib` Python 3.11 ile geldi; CI 3.10'da da koşuyor ve test orada
`ModuleNotFoundError` ile düşerdi. CI'a gitmeden fark edildi ve test, sürüm
satırını düz okuyacak şekilde yeniden yazıldı.

**Test komutu ve gerçek sonuç.**
```
$ phantom-core --version
phantom-core 0.5.0
$ pytest tests/unit/test_config_and_logging.py -q
15 passed
```

**Commit.** `faz06: web paneli, kaynak izin listesi ve demo veri seti`

---

## AIL-016 · 2026-12-21 · Faz 06 · Ölçek testinin çürüttüğü iki tasarım

**Görev.** NFR-3'ü ölç: 100.000 olay 60 saniyenin altında işlenebiliyor mu?

**Prompt özeti.** "Gerçekçi bir günlük trafik üret, içine bilinen saldırılar
göm, motoru uçtan uca çalıştır; süreyi ve doğru/yanlış alarmları ölç."

**Bulgu.** Süre sorun değildi (4,7 sn). Ama AI'ın tasarladığı iki yapı ölçekte
çöktü:
1. **Olay grafiği.** Varlığı paylaşan her olay çiftini bağlıyordu. Yoğun bir
   sunucuda birkaç saniyede bir olay olduğu için bütün ortam **tek bir 91.415
   olaylık incident** oldu. Her bulgu bu incident'ın aşama derinliğini aldı,
   bulguların %61'i `high` çıktı.
2. **P-2 yatay hareket.** Tüm verideki farklı varlıkları sayıyordu. Alışık
   olduğu 2-3 makineye giren her kullanıcı tetikledi: **598 yanlış alarm.**

**İkinci öneri de reddedildi.** AI'ın ilk düzeltme önerisi P-2'ye zaman penceresi
eklemekti. Ölçüldü: yanlış alarm **1.461**'e çıktı. Yoğun kullanıcılar alışık
oldukları makineler arasında dakikalar içinde gidip geliyor; pencere, kullanıcı
başına tek bulgu yerine birden çok bulgu üretti. Yani "hız" yanlış ayırt ediciydi.

**Karar.**
- ADR-9: varlık kenarları yalnızca başarısız girişler arasında (bu bağa ihtiyaç
  duyan tek örüntü püskürtme).
- ADR-10: yatay hareketi **yenilik** tanımlar. Saldırgan makinelere birer kez
  ulaşır, kullanıcı onlarca kez döner.

**Üretecin düzeltilmesi.** İlk üreteç başarısız girişleri bağımsız olaylar olarak
üretiyordu. Gerçek kullanıcılar şifreyi yanlış yazınca saniyeler içinde tekrar
dener. Bu davranış eklendi (%90 başarılı tekrar, %10 kurtarılmamış). Bu
değişiklik, kodun hiçbir yerine dokunmadan P-3 ve P-7'nin yanlış alarmlarını
sildi. Bu yüzden TEST_REPORT 9.3'e "benchmark sonuçları, üretecin varsayımları
kadar gerçekçi" uyarısı yazıldı.

**Gerçek sonuç (tohum 7, 100k olay).**
```
              en buyuk incident   bulgu   yanlis alarm   precision
baslangic     91415               606     600            0.010
pencereli P-2 79                  1469    1463           0.004
yenilik P-2   79                  8       2              0.750
```

**Ders.** 7 satırlık örnek ve 11 senaryolu kütüphane bu hataların hiçbirini
göremezdi, çünkü içlerinde **sıradan kullanıcı** yoktu. Bir tespit sistemi
saldırılarla değil, saldırı olmayan trafikle sınanır.

**Commit.** `v0.6.0: olcekte benchmark ve buldugu uc tasarim hatasi`

---

## AIL-017 · 2026-12-21 · Faz 06 · Sıralama hatası ve ince ayarı nerede bırakmak

**Görev.** Ölçekte bulguların sıralamasını incele.

**Bulgu.** Gerçek saldırganın yatay hareket bulgusu **27,88 puanla en sondaydı**.
Şifresini üç kez yanlış giren sıradan bir kullanıcı (51,88) bile üstündeydi.
Kök neden: risk modeli kurala kördü. Başarılı giriş her yerde şiddet 1, yatay
hareket de başarılı girişlerden oluşuyor.

**Karar 1 — kabul.** Kural başına yapılandırılmış örüntü önceliği (`rule_prior`,
ADR-11). P-1'in önceliği 0 bırakıldı, böylece rehberin çalışılmış örneği (55,46)
değişmedi. Yatay hareket 27,88 → 53,76.

**Karar 2 — ret.** Tohum 2'de eşiğin tam sınırında kalan bir yanlış P-3, iki
gerçek saldırının üstüne çıktı. AI'ın önerisi P-3 eşiğini ya da önceliklerini
bunu düzeltecek kadar oynatmaktı. **Reddedildi.** 5 tohumun 4'ünde sıralama
zaten doğru. Kalan tek durumu düzeltmek için yapılacak ayar, ölçümü yapan
üretecin kendisine göre yapılmış olurdu. Bu, AIL-012'deki "kendini doğrulayan
ölçüm" hatasının aynısı, sadece bir kat daha gizli. Ölçüm olduğu gibi raporlandı.

**Gerçek sonuç (5 tohum, 100k olay).**
```
tohum  sure   dogru  yanlis  precision  yanlis>en_dusuk_saldiri
1      5.69   6      1       0.857      0
2      5.33   6      4       0.600      1
3      4.93   6      2       0.750      0
7      5.32   6      2       0.750      0
42     5.79   6      0       1.000      0
```

**Ders.** Bir ölçüm iyileştirme için kullanılır, ölçümün kendisini kazanmak
için değil. Durulacak yer, iyileştirmenin genel bir ilkeye (burada "örüntünün
kendi ciddiyeti") dayanmayı bırakıp belirli bir veri örneğine uymaya başladığı
yerdir.

**Commit.** `v0.6.0: olcekte benchmark ve buldugu uc tasarim hatasi`
