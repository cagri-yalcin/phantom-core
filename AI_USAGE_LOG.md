# AI_USAGE_LOG — Phantom Core

Bu günlük, projede yapay zekânın nasıl kullanıldığını, hangi önerilerin kabul
edildiğini ve **hangilerinin reddedildiğini** kayıt altına alır. Kurallar
`AI_GUIDELINES.md` içindedir.

Kullanılan araç: Claude (Anthropic) — Opus 5 / Opus 5.5.
Kod üretimi için AI kullanılmıştır; mimari kararlar, kabul ölçütleri ve
doğrulama proje sahibine aittir.

Kayıt alanları: tarih/faz · görev · prompt özeti · öneri · karar · gerekçe ·
test komutu ve gerçek sonuç · commit.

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
